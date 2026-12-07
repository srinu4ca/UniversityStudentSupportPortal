import { secureFetch } from "../services/secureApi.js";

import { useEffect, useRef, useState } from "react";
import {
    Link,
    useLocation,
    useNavigate
} from "react-router-dom";

import {
    MailCheck,
    ArrowLeft,
    ShieldCheck
} from "lucide-react";

import "./OTPVerification.css";


const API_BASE_URL = (
    import.meta.env.VITE_API_BASE_URL ||
    "http://localhost:5000/api"
).replace(/\/+$/, "");

const DEFAULT_COOLDOWN = 60;
const MAX_RESENDS = 3;


export default function LoginOTPVerification() {

    const location = useLocation();
    const navigate = useNavigate();

    const email = location.state?.email || "";

    const [otp, setOtp] = useState("");
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");

    const [isVerifying, setIsVerifying] = useState(false);
    const [isResending, setIsResending] = useState(false);

    const [resendsRemaining, setResendsRemaining] =
        useState(null);

    const [attemptsRemaining, setAttemptsRemaining] =
        useState(null);

    const [sessionExpired, setSessionExpired] =
        useState(false);

    const [cooldownUntil, setCooldownUntil] = useState(
        () => Date.now() + DEFAULT_COOLDOWN * 1000
    );

    const [retryAfter, setRetryAfter] =
        useState(DEFAULT_COOLDOWN);

    // Prevent overlapping verification and resend requests.
    const operationLock = useRef(false);

    const isBusy = isVerifying || isResending;


    // Calculate the countdown using an absolute timestamp
    // rather than relying on a decrementing counter.
    useEffect(() => {

        function updateCountdown() {

            const seconds = Math.max(
                0,
                Math.ceil(
                    (cooldownUntil - Date.now()) / 1000
                )
            );

            setRetryAfter(seconds);
        }

        updateCountdown();

        const timer = window.setInterval(
            updateCountdown,
            1000
        );

        return () => window.clearInterval(timer);

    }, [cooldownUntil]);


    function startCooldown(seconds) {

        if (
            !Number.isFinite(seconds) ||
            seconds < 0
        ) {
            seconds = DEFAULT_COOLDOWN;
        }

        const duration = Math.ceil(seconds);

        setRetryAfter(duration);

        setCooldownUntil(
            Date.now() + duration * 1000
        );
    }


    function updateSecurityState(result) {

        if (
            Number.isInteger(result?.resends_remaining) &&
            result.resends_remaining >= 0 &&
            result.resends_remaining <= MAX_RESENDS
        ) {
            setResendsRemaining(
                result.resends_remaining
            );
        }

        if (
            Number.isInteger(result?.attempts_remaining) &&
            result.attempts_remaining >= 0 &&
            result.attempts_remaining <= 5
        ) {

            setAttemptsRemaining(
                result.attempts_remaining
            );

            if (result.attempts_remaining === 0) {
                setSessionExpired(true);
                setOtp("");
            }
        }
    }


    async function handleVerify(event) {

        event.preventDefault();

        if (
            operationLock.current ||
            sessionExpired
        ) {
            return;
        }

        setError("");
        setMessage("");

        if (!/^[0-9]{6}$/.test(otp)) {

            setError(
                "Please enter a valid 6-digit OTP."
            );

            return;
        }

        operationLock.current = true;
        setIsVerifying(true);

        try {

            const response = await secureFetch(
                `${API_BASE_URL}/auth/verify-login-otp`,
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    credentials: "include",
                    cache: "no-store",
                    body: JSON.stringify({ otp })
                }
            );

            const result = await response
                .json()
                .catch(() => null);

            updateSecurityState(result);

            if (
                response.status === 401 ||
                response.status === 403
            ) {

                setSessionExpired(true);
                setOtp("");

                setError(
                    result?.message ||
                    "Your login session has expired. Please log in again."
                );

                return;
            }

            if (response.status === 429) {

                setError(
                    result?.message ||
                    "Too many verification requests. Please wait before trying again."
                );

                return;
            }

            if (!response.ok) {

                setError(
                    result?.message ||
                    "Login OTP verification failed. Please try again."
                );

                return;
            }

            if (
                !result ||
                result.status !== "success"
            ) {

                setError(
                    "Unexpected server response. Please log in again."
                );

                return;
            }

            // Confirm that an authenticated student
            // session has actually been established.
            const sessionResponse = await secureFetch(
                `${API_BASE_URL}/auth/session`,
                {
                    credentials: "include",
                    cache: "no-store"
                }
            );

            const sessionData = await sessionResponse
                .json()
                .catch(() => null);

            if (
                !sessionResponse.ok ||
                sessionData?.authenticated !== true ||
                !["student", "staff", "admin"].includes(sessionData.user?.role)
            ) {

                setSessionExpired(true);
                setOtp("");

                setError(
                    "A valid portal session could not be confirmed. Please log in again."
                );

                return;
            }

            setOtp("");

            navigate(
                sessionData.user.role === "admin" ? "/admin-dashboard" : sessionData.user.role === "staff" ? "/staff-dashboard" : "/student-dashboard",
                { replace: true }
            );

        } catch {

            setError(
                "Unable to confirm login. Please check your connection and try again."
            );

        } finally {

            operationLock.current = false;
            setIsVerifying(false);
        }
    }


    async function handleResend() {

        if (
            operationLock.current ||
            sessionExpired ||
            Date.now() < cooldownUntil ||
            resendsRemaining === 0
        ) {
            return;
        }

        operationLock.current = true;

        setIsResending(true);
        setError("");
        setMessage("");

        try {

            const response = await secureFetch(
                `${API_BASE_URL}/auth/resend-login-otp`,
                {
                    method: "POST",
                    credentials: "include",
                    cache: "no-store",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({})
                }
            );

            const result = await response
                .json()
                .catch(() => null);

            updateSecurityState(result);

            if (
                response.status === 401 ||
                response.status === 403
            ) {

                setSessionExpired(true);
                setOtp("");

                setError(
                    result?.message ||
                    "Your login session is no longer valid. Please log in again."
                );

                return;
            }

            if (response.status === 429) {

                if (result?.resends_remaining !== 0) {

                    const header = response.headers.get(
                        "Retry-After"
                    );

                    const serverDelay =
                        result?.retry_after ??
                        (header === null
                            ? DEFAULT_COOLDOWN
                            : Number(header));

                    startCooldown(serverDelay);
                }

                setError(
                    result?.message ||
                    "Too many resend requests. Please wait before trying again."
                );

                return;
            }

            if (response.status === 503) {

                // The backend may already have replaced
                // the old OTP despite email delivery failure.
                setOtp("");

                startCooldown(
                    result?.retry_after ??
                    DEFAULT_COOLDOWN
                );

                setError(
                    result?.message ||
                    "Unable to deliver the replacement code. Please try again later."
                );

                return;
            }

            if (!response.ok) {

                // A concurrent request may have changed
                // the current verification state.
                if (response.status === 409) {
                    setOtp("");
                    startCooldown(DEFAULT_COOLDOWN);
                }

                setError(
                    result?.message ||
                    "Unable to resend the verification code."
                );

                return;
            }

            if (
                !result ||
                result.status !== "success"
            ) {

                setOtp("");
                startCooldown(DEFAULT_COOLDOWN);

                setError(
                    "Unable to confirm whether a replacement code was issued. Please check your email."
                );

                return;
            }

            // A successful resend invalidates the old OTP.
            setOtp("");

            startCooldown(
                result.retry_after ??
                DEFAULT_COOLDOWN
            );

            setMessage(
                result.message ||
                "A new login verification code has been sent to your email."
            );

        } catch {

            // The request may have reached the server.
            // Avoid immediately repeating the operation.
            setOtp("");
            startCooldown(DEFAULT_COOLDOWN);

            setError(
                "Unable to confirm the resend request. Please check your email before trying again."
            );

        } finally {

            operationLock.current = false;
            setIsResending(false);
        }
    }


    const minutes = String(
        Math.floor(retryAfter / 60)
    ).padStart(2, "0");

    const seconds = String(
        retryAfter % 60
    ).padStart(2, "0");


    return (

        <main className="otp-page">

            <div className="otp-card">

                <div className="otp-icon">
                    <MailCheck size={40} />
                </div>

                <h1>Verify Your Login</h1>

                <p className="otp-description">
                    Enter the 6-digit login verification code
                    sent to your registered email address.
                </p>

                <p className="otp-email">
                    {email || "Your registered email address"}
                </p>

                <form onSubmit={handleVerify}>

                    <label htmlFor="login-otp">
                        Login Verification Code
                    </label>

                    <input
                        id="login-otp"
                        className="otp-input"
                        type="text"
                        inputMode="numeric"
                        autoComplete="one-time-code"
                        maxLength={6}
                        value={otp}
                        onChange={(event) => {

                            setOtp(
                                event.target.value
                                    .replace(/\D/g, "")
                                    .slice(0, 6)
                            );

                            setError("");
                        }}
                        placeholder="Enter 6-digit OTP"
                        disabled={
                            isBusy || sessionExpired
                        }
                        required
                    />

                    {error && (
                        <p
                            className="otp-error"
                            role="alert"
                        >
                            {error}
                        </p>
                    )}

                    {message && (
                        <p
                            className="otp-message"
                            role="status"
                        >
                            {message}
                        </p>
                    )}

                    {attemptsRemaining !== null && (
                        <p className="otp-attempts">
                            {attemptsRemaining}
                            {" "}verification attempts remaining
                        </p>
                    )}

                    <button
                        type="submit"
                        className="otp-verify"
                        disabled={
                            isBusy || sessionExpired
                        }
                    >
                        <ShieldCheck size={18} />

                        {isVerifying
                            ? "Verifying..."
                            : "Verify & Login"}
                    </button>

                </form>

                {!sessionExpired && (

                    <div className="otp-resend-section">

                        <p className="otp-resend-text">
                            Didn't receive the code?
                        </p>

                        <button
                            type="button"
                            className="otp-resend"
                            onClick={handleResend}
                            disabled={
                                isBusy ||
                                retryAfter > 0 ||
                                resendsRemaining === 0
                            }
                        >

                            {isResending
                                ? "Sending..."
                                : resendsRemaining === 0
                                    ? "Maximum resends reached"
                                    : retryAfter > 0
                                        ? `Resend OTP in ${minutes}:${seconds}`
                                        : "Resend OTP"}

                        </button>

                        {resendsRemaining !== null && (
                            <p className="otp-resend-remaining">
                                {resendsRemaining}
                                {" "}resends remaining
                            </p>
                        )}

                    </div>
                )}

                {sessionExpired && (

                    <p className="otp-message">
                        Please return to login to start
                        a new authentication session.
                    </p>
                )}

                <Link
                    to="/"
                    className="otp-back"
                    aria-disabled={isBusy}
                    onClick={(event) => {

                        if (operationLock.current) {
                            event.preventDefault();
                        }
                    }}
                >
                    <ArrowLeft size={17} />
                    Back to Login
                </Link>

                <p className="otp-footer">
                    University Student Support Portal
                </p>

            </div>

        </main>
    );
}
