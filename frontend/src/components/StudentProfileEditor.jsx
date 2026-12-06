import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { CircleUserRound, Lock, Pencil, Save } from "lucide-react";
import { updateStudentProfile, isAuthenticationError } from "../services/studentApi";
import "./StudentProfileEditor.css";

const fields = [["first_name", "First Name", 100, true], ["middle_name", "Middle Name", 100, false], ["last_name", "Last Name", 100, true], ["course", "Course", 150, false], ["semester", "Semester", 50, false]];
const draftFrom = profile => Object.fromEntries(fields.map(([key]) => [key, profile[key] ?? ""]));

export default function StudentProfileEditor({ profile, onSaved }) {
    const navigate = useNavigate();
    const [editing, setEditing] = useState(false);
    const [draft, setDraft] = useState(() => draftFrom(profile));
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");
    async function save(event) {
        event.preventDefault();
        if (busy || !editing) return;
        const payload = {};
        for (const [key, label, max, required] of fields) {
            const value = draft[key].trim();
            if ((required && !value) || value.length > max || /[\x00-\x1f\x7f-\x9f]/.test(value)) {
                setError(`Please enter a valid ${label}.`); return;
            }
            if ((value || null) !== (profile[key] || null)) payload[key] = value || null;
        }
        if (!Object.keys(payload).length) { setEditing(false); setMessage("No changes to save."); setError(""); return; }
        setBusy(true); setError(""); setMessage("");
        try {
            const updated = await updateStudentProfile(payload);
            onSaved(updated); setDraft(draftFrom(updated)); setEditing(false);
            setMessage("Profile updated successfully.");
        } catch (err) {
            if (isAuthenticationError(err)) navigate("/", { replace: true });
            else setError(err.message || "Unable to update profile.");
        } finally { setBusy(false); }
    }
    function field([key, label, max, required]) {
        return <label key={key}>{label}{required ? " *" : ""}<input value={editing ? draft[key] : profile[key] ?? ""} readOnly={!editing} disabled={busy} maxLength={max} required={required} onChange={e => setDraft(old => ({ ...old, [key]: e.target.value }))} /></label>;
    }
    return <section className="sp-editor">
        <p>View and manage your personal information.</p>
        <div className="sp-card sp-heading"><CircleUserRound size={48}/><div><h2>{[profile.first_name, profile.middle_name, profile.last_name].filter(Boolean).join(" ")}</h2><p>{profile.student_id}</p></div></div>
        {message && <p className="sp-success" role="status">{message}</p>}
        {error && <p className="sp-error" role="alert">{error}</p>}
        <form className="sp-card" onSubmit={save}>
            <div className="sp-heading"><h2>Personal Information</h2>{!editing && <button type="button" onClick={() => {setDraft(draftFrom(profile)); setEditing(true); setMessage(""); setError("");}}><Pencil size={16}/> Edit Profile</button>}</div>
            <div className="sp-grid">{fields.slice(0,3).map(field)}<label>Student ID <Lock size={13}/><input readOnly value={profile.student_id}/></label><label className="sp-wide">Email Address <Lock size={13}/><input readOnly value={profile.email}/></label></div>
            <h2>Academic Information</h2><div className="sp-grid">{fields.slice(3).map(field)}</div>
            {editing && <div className="sp-actions"><button type="button" className="sp-cancel" disabled={busy} onClick={() => {setDraft(draftFrom(profile));setEditing(false);setError("");setMessage("");}}>Cancel</button><button disabled={busy} type="submit"><Save size={16}/>{busy ? "Saving..." : "Save Changes"}</button></div>}
        </form>
        <div className="sp-card"><h2>Account Information</h2><dl><dt>Account Role</dt><dd>{profile.role}</dd><dt>Account Status</dt><dd>{profile.is_active ? "Active" : "Inactive"}</dd><dt>Email Verification</dt><dd>{profile.is_email_verified ? "Verified" : "Unverified"}</dd></dl></div>
    </section>;
}
