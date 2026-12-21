import {useEffect,useState} from "react";
import {createRoot} from "react-dom/client";

type Incident = {id:string; time:string; source:string; suspects:{service:string}[];
  recovery:null|{verified:boolean}; action:string; signals:number; uncertain:boolean};

function History(){
 const [items,setItems]=useState<Incident[]>([]);
 const [status,setStatus]=useState("Loading history…");
 const [filter,setFilter]=useState("");
 useEffect(()=>{
  let live=true;
  async function refresh(){
   try {
    const r=await fetch("/api/history");
    if(!r.ok) throw Error();
    const rows=await r.json();
    if(live){setItems(rows);setStatus("Updated "+new Date().toLocaleTimeString())}
   }catch{if(live)setStatus("Unable to update history")}
  }
  refresh();
  const interval=setInterval(refresh,10000);
  return ()=>{live=false;clearInterval(interval)};
 },[]);
 const visible=items.filter(r=>[r.source,r.suspects[0]?.service,r.id].join(" ").toLowerCase().includes(filter.toLowerCase()));
 return <main><a href="/">← Incident desk</a><h1>Investigation history</h1>
  <div className="bar"><input aria-label="Search history" placeholder="Search service, source or ID" value={filter} onChange={e=>setFilter(e.target.value)}/>
  <small>{status} · {visible.length} reports</small></div>
  {visible.map(r=><article key={r.id}>
    <small>{new Date(r.time).toLocaleString()} · {r.source} · {r.id.slice(0,8)}</small>
    <h2>{r.suspects[0]?.service??"Healthy"} <span>{r.recovery?(r.recovery.verified?"Verified":"Failed"):r.uncertain?"Uncertain":r.signals+" alert windows"}</span></h2>
    <p>{r.action}</p></article>)}</main>
}
createRoot(document.getElementById("app")!).render(<History/>);
