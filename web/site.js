(function(){
  const links=[["/","Trending"],["/new","New pools"],["/watch","Watchlist"],["/how","How it works"],["/creators","For creators"]];
  const here=location.pathname.replace(/\/$/,"")||"/";
  const mk=(href,txt)=>{const a=document.createElement("a");a.href=href;a.textContent=txt;if(href===here||(href==="/"&&here==="/trending"))a.setAttribute("aria-current","page");return a};
  if(!document.querySelector('link[rel=icon][href$="logo.svg"]')){document.querySelectorAll("link[rel=icon]").forEach(l=>l.remove());const l=document.createElement("link");l.rel="icon";l.type="image/svg+xml";l.href="/logo.svg";document.head.append(l)}
  const hd=document.getElementById("hd");
  if(hd){
    const m=hd.querySelector(".mark");if(m){m.replaceChildren();const i=new Image();i.src="/logo.svg";i.alt="";i.width=30;i.height=30;const s=document.createElement("span");s.append("True");const b=document.createElement("b");b.textContent="Chart";s.append(b);m.append(i,s)}
    if(!document.getElementById("f")){
      const f=document.createElement("form");f.className="hf";f.autocomplete="off";
      const NS="http://www.w3.org/2000/svg",sv=document.createElementNS(NS,"svg");sv.setAttribute("viewBox","0 0 24 24");
      const ci=document.createElementNS(NS,"circle");ci.setAttribute("cx","11");ci.setAttribute("cy","11");ci.setAttribute("r","7");
      const pa=document.createElementNS(NS,"path");pa.setAttribute("d","m20 20-3.5-3.5");sv.append(ci,pa);f.append(sv);
      const i=document.createElement("input");i.id="q";i.placeholder="Paste a Solana or NEAR address to check it";i.setAttribute("aria-label","Coin address");i.spellcheck=false;
      const k=document.createElement("kbd");k.textContent="/";const b=document.createElement("button");b.textContent="Check";
      f.append(i,k,b);f.onsubmit=e=>{e.preventDefault();const v=i.value.trim();if(v)location.href="/coin/"+encodeURIComponent(v)};hd.append(f);
      document.addEventListener("keydown",e=>{if(e.key==="/"&&!/INPUT|TEXTAREA/.test(document.activeElement.tagName)){e.preventDefault();i.focus()}});
    }
    const n=document.createElement("nav");n.setAttribute("aria-label","Site");links.forEach(l=>n.append(mk(...l)));hd.append(n);fetch("/api/price").then(r=>{if(r.ok){const u=mk("/pay","Update token info");u.className="hcta";n.append(u)}}).catch(()=>{});
  }
  const ft=document.getElementById("ft");
  if(ft){const s=document.createElement("span");s.textContent="Verdicts combine chain reads and market data and are not financial advice. No flags means none of our checks fired, not that a coin is safe. Market data by Solana Tracker; second source: Data by CoinGecko API.";ft.append(s);links.forEach(l=>ft.append(mk(...l)))}
})();
