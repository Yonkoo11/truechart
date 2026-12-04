(function(){
  const links=[["/trending","Trending"],["/new","New pools"],["/watch","Watchlist"],["/how","How it works"],["/creators","For creators"]];
  const here=location.pathname.replace(/\/$/,"");
  const mk=(href,txt)=>{const a=document.createElement("a");a.href=href;a.textContent=txt;if(href===here)a.setAttribute("aria-current","page");return a};
  const hd=document.getElementById("hd");
  if(hd&&!document.getElementById("f")){const f=document.createElement("form");f.className="hf";f.autocomplete="off";const i=document.createElement("input");i.placeholder="Paste a coin address";i.setAttribute("aria-label","Coin address");i.spellcheck=false;const b=document.createElement("button");b.textContent="Check";f.append(i,b);f.onsubmit=e=>{e.preventDefault();const v=i.value.trim();if(v)location.href="/coin/"+encodeURIComponent(v)};hd.append(f)}
  if(hd){const n=document.createElement("nav");n.setAttribute("aria-label","Site");links.forEach(l=>n.append(mk(...l)));hd.append(n)}
  const ft=document.getElementById("ft");
  if(ft){const s=document.createElement("span");s.textContent="Verdicts combine chain reads and market data and are not financial advice. No flags means none of our checks fired, not that a coin is safe.";ft.append(s,mk("/","Check a coin"));links.forEach(l=>ft.append(mk(...l)))}
})();
