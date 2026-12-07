import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, BellOff, Check, CheckCheck, ClipboardCheck, UserRoundCheck, RefreshCw, MessageSquare, CircleCheck, Archive } from "lucide-react";
import { getNotifications, markNotificationRead, markAllNotificationsRead } from "../services/studentApi";
import "./StudentNotifications.css";
const icons = {submitted:ClipboardCheck, assigned:UserRoundCheck, reassigned:UserRoundCheck, in_progress:RefreshCw, resumed:RefreshCw, awaiting:MessageSquare, closed:CircleCheck, archived:Archive};
export default function StudentNotifications({onUnread}) {
    const navigate = useNavigate();
    const [filter,setFilter] = useState("all");
    const [page,setPage] = useState(1);
    const [data,setData] = useState(null);
    const [error,setError] = useState("");
    const [busy,setBusy] = useState(false);
    const [reload,setReload] = useState(0);
    useEffect(() => {
        const controller = new AbortController();
        let pending = false;
        async function load() {
            if (pending || busy) return;
            pending = true;
            try {
                const result = await getNotifications(filter,page,controller.signal);
                if (!controller.signal.aborted) {setData(result); onUnread(result.summary.unread); setError("");}
            } catch(e) {
                if (!controller.signal.aborted) {
                    if ([401,403].includes(e.status)) navigate("/",{replace:true});
                    else setError(e.message);
                }
            } finally {pending=false;}
        }
        load();
        const timer = setInterval(load,30000);
        return () => {clearInterval(timer);controller.abort();};
    },[filter,page,reload,busy,navigate,onUnread]);
    async function mark(item, open=false) {
        if (busy) return;
        setBusy(true); setError("");
        try {
            if (!item || !item.is_read) {
                const result = item ? await markNotificationRead(item.id) : await markAllNotificationsRead();
                onUnread(result.summary.unread);
                setData(old => old ? {...old,summary:result.summary,items:old.items.map(n => !item || n.id===item.id ? {...n,is_read:true}:n).filter(n=>filter==="all" || !n.is_read)} : old);
            }
            if (open && !item.archived) navigate(`/student/requests/${encodeURIComponent(item.request_reference)}`);
        } catch(e) {
            if ([401,403].includes(e.status)) navigate("/",{replace:true}); else setError(e.message);
        } finally {setBusy(false);setReload(x=>x+1);}
    }
    return <section className="student-notifications">
        <h1>Notifications</h1><p>Stay updated with your support requests.</p>
        <div className="notification-panel">
            <div className="notification-toolbar"><h2>Your Notifications</h2><button disabled={busy || !data?.summary.unread} onClick={()=>mark(null)}><CheckCheck size={17}/> Mark all as read</button></div>
            <div className="notification-filters" aria-label="Notification filters">{["all","unread"].map(f=><button key={f} aria-pressed={filter===f} disabled={busy} onClick={()=>{if(filter!==f){setData(null);setFilter(f);setPage(1);}}}>{f==="all"?"All":"Unread"}{data?` (${data.summary[f==="all"?"total":"unread"]})`:""}</button>)}</div>
            {error && <div role="alert">{error} <button onClick={()=>setReload(x=>x+1)}>Retry</button></div>}
            {!data && !error && <p role="status">Loading notifications…</p>}
            {data?.items.map(n=>{const Icon=icons[n.type]||Bell;return <article key={n.id} className={`notification-item ${n.is_read?"":"notification-unread"}`}>
                <span className={`notification-icon notification-${n.type}`}><Icon size={20}/></span>
                <div className="notification-copy"><h3>{n.title}{!n.is_read && <span className="notification-dot" aria-label="Unread"/>}</h3><p>{n.message}</p><div className="notification-meta">{n.request_reference} · {new Date(n.created_at).toLocaleString("en-GB")}</div>
                <div className="notification-actions">{n.archived?<span>Archived request</span>:<button disabled={busy} onClick={()=>mark(n,true)}>View Request</button>}{!n.is_read&&<button disabled={busy} onClick={()=>mark(n)}><Check size={15}/> Mark as read</button>}</div></div></article>;})}
            {data && !data.items.length && <div className="notification-empty"><BellOff size={32}/><p>No {filter==="unread"?"unread ":""}notifications</p><p>You're all caught up.</p></div>}
            {data && data.total>0 && <div className="notification-pagination"><span>Showing {Math.min((data.page-1)*5+1,data.total)}–{Math.min(data.page*5,data.total)} of {data.total}</span><button disabled={busy||data.page<=1} onClick={()=>{setPage(data.page-1);setData(null);}}>Previous</button><span>{data.page} / {data.pages}</span><button disabled={busy||data.page>=data.pages} onClick={()=>{setPage(data.page+1);setData(null);}}>Next</button></div>}
        </div></section>;
}
