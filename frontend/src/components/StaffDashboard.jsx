import { secureFetch } from "../services/secureApi.js";
import { useCallback, useEffect, useLayoutEffect, useState, useRef } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { GraduationCap, ClipboardList, LogOut, UserRound, ArrowLeft, Search } from 'lucide-react';
import './StaffDashboard.css';

const requestStatusLabel = (status) => status === "New" ? "Open" : status;

const BASE = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:5000/api').replace(/\/+$/, '');
const STATUSES = ['New', 'In Progress', 'Awaiting Student', 'Closed'];
const date = value => value ? new Date(value).toLocaleString('en-GB') : '—';
async function api(path, {method='GET', body, signal}={}) {
    const response = await secureFetch(BASE + path, {method, credentials:'include', cache:'no-store', signal,
        headers: {Accept:'application/json', ...(body === undefined ? {} : {'Content-Type':'application/json'})},
        ...(body === undefined ? {} : {body:JSON.stringify(body)})});
    const data = await response.json().catch(() => null);
    if (!response.ok || !data) {
        const e = new Error(response.status >= 500 ? 'Server unavailable. Please retry.' : data?.message || 'Request failed.');
        e.status = response.status; throw e;
    }
    return data;
}
export default function StaffDashboard() {
    const navigate = useNavigate();
    const {reference} = useParams();
    const [profile,setProfile] = useState(null);
    const [data,setData] = useState(null);
    const [detail,setDetail] = useState(null);
    const [draft,setDraft] = useState('');
    const [query,setQuery] = useState('');
    const [status,setStatus] = useState('');
    const [category,setCategory] = useState('');
    const [page,setPage] = useState(1);
    const [reload,setReload] = useState(0);
    const [loading,setLoading] = useState(true);
    const [error,setError] = useState('');
    const [message,setMessage] = useState('');
    const [target,setTarget] = useState('');
    const [note,setNote] = useState('');
    const [editing,setEditing] = useState(null);
    const [busy,setBusy] = useState(false);
    const [showProfile,setShowProfile] = useState(false);
    const lock = useRef(false);
    const table = useRef(null);
    const activeRef = useRef(reference);
    useLayoutEffect(() => {
        activeRef.current = reference;
        return () => { activeRef.current = null; };
    }, [reference]);
    const path = `/staff/requests/${encodeURIComponent(reference || '')}`;
    const fail = useCallback((e) => {
        if (e.status === 401 || e.status === 403) navigate('/', {replace:true});
        else setError(e.message || 'Unable to connect. Please retry.');
    }, [navigate]);
    useEffect(() => {
        const controller = new AbortController(); const signal = controller.signal;
        async function loadStaffData() {
            // Defer the reset until the request starts so cancelled effects leave state alone.
            await Promise.resolve();
            if (signal.aborted) return;
            setLoading(true); setError(''); setData(null); setDetail(null); setTarget(''); setNote(''); setEditing(null);
            const session = await api('/auth/session',{signal});
            if (signal.aborted) return;
            if (session.authenticated !== true || session.user?.role !== 'staff') { navigate('/',{replace:true}); return; }
            const p = await api('/staff/profile',{signal});
            if (signal.aborted) return;
            setProfile(p.profile);
            if (reference) {
                const result = await api(path,{signal});
                if (!signal.aborted) setDetail(result);
            } else {
                const params = new URLSearchParams({q:query,status,category,page:String(page)});
                const result = await api(`/staff/requests?${params}`,{signal});
                if (!signal.aborted) setData(result);
            }
        }
        loadStaffData().catch(e => {if (!signal.aborted) fail(e);}).finally(() => {if (!signal.aborted) setLoading(false);});
        return () => controller.abort();
    },[reference,path,query,status,category,page,reload,navigate,fail]);
    async function mutate(endpoint,method,body) {
        if (lock.current) return;
        lock.current=true; setBusy(true); setError(''); setMessage('');
        const started = reference;
        try {
            const result = await api(endpoint,{method,body});
            if (activeRef.current === started) {setMessage(result.message); setReload(x=>x+1);}
        } catch(e) {if (activeRef.current === started) fail(e);}
        finally {lock.current=false; setBusy(false);}
    }
    async function logout() {
        if(lock.current) return;
        lock.current=true; setBusy(true);
        try {await api('/auth/logout',{method:'POST'}); navigate('/',{replace:true});}
        catch(e){fail(e);} finally{lock.current=false;setBusy(false);}
    }
    const current = reference && detail?.request?.request_reference === reference ? detail.request : null;
    return <main className="staff-portal">
        <header className="staff-header"><GraduationCap size={30}/><strong>University Student Support</strong><span>Staff Portal</span></header>
        <nav className="staff-nav" aria-label="Staff navigation">
            <Link to="/staff-dashboard" onClick={()=>{setShowProfile(false);setMessage('');}}>Home</Link>
            <Link to="/staff-dashboard" onClick={()=>{setShowProfile(false);setMessage('');requestAnimationFrame(()=>table.current?.focus());}}>Assigned Requests</Link>
            <button onClick={()=>setShowProfile(v=>!v)}><UserRound size={16}/> My Profile</button>
            <button className="staff-logout" disabled={busy} onClick={logout}><LogOut size={16}/> Logout</button>
        </nav>
        <div className="staff-content">
        {showProfile && profile && <section className="staff-panel"><h2>My Profile</h2><p>{profile.name} · {profile.staff_id} · {profile.department || 'Department not specified'}</p><button onClick={()=>setShowProfile(false)}>Close profile</button></section>}
        {error && <div className="staff-error" role="alert">{error} <button disabled={busy} onClick={()=>setReload(x=>x+1)}>Reload</button></div>}
        {message && <p role="status" className="staff-message">{message}</p>}
        {loading && <p role="status">Loading staff information…</p>}
        {!reference && profile && <section className="staff-welcome"><div><h1>Welcome, {profile.name}!</h1><p>Manage your assigned requests and support students effectively.</p><button onClick={()=>table.current?.focus()}>View Assigned Requests</button></div><ClipboardList size={78} strokeWidth={1.3} aria-hidden="true"/></section>}
        {!reference && data && !loading && <>
            <section className="staff-stats" aria-label="Assigned request statistics">{[['Total Assigned','total'],['In Progress','In Progress'],['Awaiting Student','Awaiting Student'],['Closed','Closed']].map(([label,key])=><article key={key}><span>{label}</span><strong>{data.counts[key]}</strong></article>)}</section>
            <section className="staff-panel" ref={table} tabIndex={-1}><h2>Assigned Support Requests</h2>
                <form className="staff-filters" onSubmit={e=>{e.preventDefault();setPage(1);setQuery(draft.trim());}}>
                    <label>Search <input maxLength={200} value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Request ID, subject or student"/></label><button type="submit"><Search size={16}/> Search</button>
                    <label>Status <select value={status} onChange={e=>{setStatus(e.target.value);setPage(1);}}><option value="">All statuses</option>{STATUSES.map(x=><option key={x} value={x}>{requestStatusLabel(x)}</option>)}</select></label>
                    <label>Category <select value={category} onChange={e=>{setCategory(e.target.value);setPage(1);}}><option value="">All categories</option>{data.categories.map(x=><option key={x}>{x}</option>)}</select></label>
                </form>
                <div className="staff-table-wrap"><table><thead><tr>{['Request ID','Student','Category / Subject','Status','Updated','Action'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{data.requests.map(r=><tr key={r.request_reference}><td className="staff-reference">{r.request_reference}</td><td>{r.student}</td><td>{r.category}<small>{r.subject}</small></td><td><span className={'staff-status status-'+r.status.replaceAll(' ','-')}>{requestStatusLabel(r.status)}</span></td><td>{date(r.updated_at)}</td><td><Link onClick={()=>setMessage('')} to={`/staff/requests/${encodeURIComponent(r.request_reference)}`}>View</Link></td></tr>)}</tbody></table></div>
                {!data.requests.length && <p>No assigned requests match your filters.</p>}
                <footer className="staff-pagination"><span>{data.pagination.total ? `Showing ${(data.pagination.page-1)*data.pagination.per_page+1}–${(data.pagination.page-1)*data.pagination.per_page+data.requests.length} of ${data.pagination.total}` : '0 requests'}</span><button disabled={data.pagination.page<=1} onClick={()=>setPage(data.pagination.page-1)}>Previous</button><span>{data.pagination.page} / {Math.max(1,data.pagination.pages)}</span><button disabled={data.pagination.page>=data.pagination.pages} onClick={()=>setPage(data.pagination.page+1)}>Next</button></footer>
            </section></>}
        {reference && <Link className="staff-back" to="/staff-dashboard" onClick={()=>setMessage('')}><ArrowLeft size={18}/> Back to Dashboard</Link>}
        {reference && current && !loading && <><section className="staff-panel staff-detail"><h1>Request Details</h1><p className="staff-reference">{current.request_reference}</p><dl>{[['Student',current.student],['Student ID',current.student_id],['Course',current.course],['Category',current.category],['Status',requestStatusLabel(current.status)],['Submitted',date(current.created_at)],['Updated',date(current.updated_at)],['Closed',date(current.closed_at)]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v || '—'}</dd></div>)}</dl><h2>{current.subject}</h2><p className="staff-plain">{current.description}</p>
        {current.allowed_statuses.length>0 && <form className="staff-filters" onSubmit={e=>{e.preventDefault();if(target==='Closed'&&!window.confirm('Close this request? Closed requests are read-only.'))return;mutate(path+'/status','PATCH',{status:target,expected_status:current.status});}}><label>Next status <select required value={target} onChange={e=>setTarget(e.target.value)}><option value="">Select status</option>{current.allowed_statuses.map(x=><option key={x} value={x}>{requestStatusLabel(x)}</option>)}</select></label><button disabled={busy||!target}>Update status</button></form>}</section>
        <section className="staff-panel"><h2>Confidential internal case notes</h2><p>Visible only to authorised assigned Staff. Never include unnecessary sensitive information.</p>
        {current.status!=='Closed' && <form onSubmit={e=>{e.preventDefault();mutate(path+'/notes'+(editing===null?'':`/${editing}`),editing===null?'POST':'PATCH',{note});}}><label>{editing===null?'New note':'Edit your note'}<textarea required maxLength={5000} value={note} onChange={e=>setNote(e.target.value)} rows={4}/></label><small>{note.length}/5000</small><div><button disabled={busy||!note.trim()}>Save note</button>{editing!==null&&<button type="button" onClick={()=>{setEditing(null);setNote('');}}>Cancel edit</button>}</div></form>}
        {detail.notes.map(n=><article className="staff-note" key={n.id}><strong>{n.author}</strong><small>Created {date(n.created_at)} · Updated {date(n.updated_at)}</small><p className="staff-plain">{n.note}</p>{n.editable&&<button disabled={busy} onClick={()=>{setEditing(n.id);setNote(n.note);}}>Edit note</button>}</article>)}{!detail.notes.length&&<p>No internal notes yet.</p>}</section></>}
        </div>
    </main>;
}
