import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, GraduationCap } from "lucide-react";
import { secureFetch } from "../services/secureApi.js";
import "./ForgotPassword.css";

async function resetRequest(action, payload) {
    const response = await secureFetch(`/api/auth/password-reset/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    const result = await response.json().catch(() => null);
    if (!response.ok || !result) {
        throw new Error(result?.message || "Unable to continue. Please try again shortly.");
    }
    return result.message;
}

const headings = {
    request: "Forgot password?",
    verify: "Enter your reset code",
    complete: "Choose a new password",
    done: "Password updated",
};

export default function ForgotPassword() {
    const [step, setStep] = useState("request");
    const [email, setEmail] = useState("");
    const [code, setCode] = useState("");
    const [password, setPassword] = useState("");
    const [confirmation, setConfirmation] = useState("");
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const heading = useRef(null);

    function changeStep(next) {
        setStep(next);
        heading.current?.focus();
    }

    async function perform(action, payload, next) {
        setBusy(true);
        setError("");
        setMessage("");
        try {
            setMessage(await resetRequest(action, payload));
            if (action === "request") setCode("");
            if (action === "complete") {
                setPassword("");
                setConfirmation("");
            }
            if (next) changeStep(next);
        } catch (err) {
            setError(err.message || "Unable to continue. Please try again.");
        } finally {
            setBusy(false);
        }
    }

    function submit(event) {
        event.preventDefault();
        if (step === "request") {
            void perform("request", { email: email.trim() }, "verify");
        } else if (step === "verify") {
            void perform("verify", { email: email.trim(), code }, "complete");
        } else if (password !== confirmation) {
            setError("The passwords do not match.");
        } else {
            void perform("complete", { password }, "done");
        }
    }

    return (
        <main className="password-recovery">
            <section className="password-recovery-card" aria-labelledby="password-recovery-heading">
                <div className="password-recovery-brand">
                    <GraduationCap size={26} aria-hidden="true" />
                    <span>University Student Support</span>
                </div>
                <h1 id="password-recovery-heading" ref={heading} tabIndex={-1}>{headings[step]}</h1>
                {step === "request" && <p>Enter the email address you use to sign in.</p>}
                {step === "verify" && <p>Enter the six-digit code sent to your email. It expires after five minutes.</p>}
                {message && <p role="status">{message}</p>}
                {error && <p role="alert" className="password-recovery-error">{error}</p>}

                {step !== "done" && (
                    <form onSubmit={submit}>
                        {step === "request" && (
                            <label>Email address
                                <input type="email" autoComplete="email" required maxLength={255}
                                    value={email} disabled={busy} onChange={(event) => setEmail(event.target.value)} />
                            </label>
                        )}
                        {step === "verify" && (
                            <label>Reset code
                                <input type="text" inputMode="numeric" autoComplete="one-time-code"
                                    pattern="[0-9]{6}" maxLength={6} required value={code} disabled={busy}
                                    onChange={(event) => setCode(event.target.value)} />
                            </label>
                        )}
                        {step === "complete" && (
                            <>
                                <label>New password
                                    <input type="password" autoComplete="new-password" required minLength={12} maxLength={128}
                                        aria-describedby="reset-password-rules" value={password} disabled={busy}
                                        onChange={(event) => setPassword(event.target.value)} />
                                </label>
                                <p id="reset-password-rules">Use 12–128 characters with an uppercase letter, a number and a special character.</p>
                                <label>Confirm new password
                                    <input type="password" autoComplete="new-password" required minLength={12} maxLength={128}
                                        value={confirmation} disabled={busy}
                                        onChange={(event) => setConfirmation(event.target.value)} />
                                </label>
                            </>
                        )}
                        <button className="password-recovery-submit" type="submit" disabled={busy}>
                            {busy ? "Please wait…" : { request: "Send reset code", verify: "Verify code", complete: "Reset password" }[step]}
                        </button>
                    </form>
                )}
                {step === "verify" && (
                    <button className="password-recovery-link" type="button" disabled={busy}
                        onClick={() => void perform("request", { email: email.trim() })}>
                        Request another code
                    </button>
                )}
                {(step === "verify" || step === "complete") && (
                    <button className="password-recovery-link" type="button" disabled={busy}
                        onClick={() => { setError(""); setMessage(""); setCode(""); setPassword(""); setConfirmation(""); changeStep("request"); }}>
                        Start again
                    </button>
                )}
                <Link to="/" className="password-recovery-link">
                    <ArrowLeft size={16} aria-hidden="true" /> Back to sign in
                </Link>
            </section>
        </main>
    );
}
