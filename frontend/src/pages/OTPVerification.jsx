import { secureFetch } from "../services/secureApi.js";

import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { MailCheck, ArrowLeft, ShieldCheck } from "lucide-react";
import "./OTPVerification.css";

export default function OTPVerification() {
    const location = useLocation();
    const navigate = useNavigate();

    const email = location.state?.email || "";

    const [otp, setOtp] = useState("");
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [isVerifying, setIsVerifying] = useState(false);
    const [isResending, setIsResending] = useState(false);
    const [retryAfter, setRetryAfter] = useState(0);
    const [isVerified, setIsVerified] = useState(false);


    useEffect(() => {
        if (retryAfter <= 0) {
            return;
        }

        const timer = setTimeout(() => {
            setRetryAfter((seconds) => Math.max(0, seconds - 1));
        }, 1000);

        return () => clearTimeout(timer);
    }, [retryAfter]);


    async function handleVerify(event) {
        event.preventDefault();

        if (isVerifying || isResending || isVerified) {
            return;
        }

        setError("");
        setMessage("");

        if (!email) {
            setError(
                "Registration email is missing. Please return to Sign Up."
            );
            return;
        }

        if (!/^\d{6}$/.test(otp)) {
            setError("Please enter a valid 6-digit OTP.");
            return;
        }

        setIsVerifying(true);

        try {
            const response = await secureFetch(
                "http://127.0.0.1:5000/api/auth/verify-otp",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    body: JSON.stringify({
                        email: email.trim().toLowerCase(),
                        otp: otp,
                    }),
                }
            );

            const result = await response.json().catch(() => null);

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
                    "OTP verification failed. Please try again."
                );
                return;
            }

            if (!result || typeof result !== "object" || Array.isArray(result)) {
                setError(
                    "Unexpected server response. Please try again later."
                );
                return;
            }

            setIsVerified(true);

            setMessage(
                "Email verified successfully! Redirecting to login..."
            );

            setOtp("");

            setTimeout(() => {
                navigate("/", { replace: true });
            }, 2000);

        } catch (error) {
            console.error("OTP verification request failed:", error);

            setError(
                "Unable to connect to the server. Please check that Flask is running."
            );

        } finally {
            setIsVerifying(false);
        }
    }


    async function handleResend() {
        if (isResending || isVerifying || isVerified || retryAfter > 0) {
            return;
        }

        setError("");
        setMessage("");

        if (!email) {
            setError("Registration email is missing. Please return to Sign Up.");
            return;
        }

        setIsResending(true);

        try {
            const response = await secureFetch(
                "http://127.0.0.1:5000/api/auth/resend-otp",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    body: JSON.stringify({
                        email: email.trim().toLowerCase(),
                    }),
                }
            );

            const result = await response.json().catch(() => null);

            if (response.status === 429) {
                const retrySeconds = Number(result?.retry_after);

                setRetryAfter(
                    Number.isFinite(retrySeconds) && retrySeconds > 0
                        ? Math.ceil(retrySeconds)
                        : 60
                );

                setError(
                    result?.message ||
                    "Too many OTP resend requests. Please wait before trying again."
                );
                return;
            }

            if (!response.ok) {
                setError(
                    result?.message ||
                    "Unable to resend OTP. Please try again."
                );
                return;
            }

            if (!result || typeof result !== "object" || Array.isArray(result)) {
                setError(
                    "Unexpected server response. Please try again later."
                );
                return;
            }

            setOtp("");
            setRetryAfter(60);

            setMessage(
                "A new verification code has been sent to your email."
            );

        } catch (error) {
            console.error("Resend OTP request failed:", error);

            setError(
                "Unable to connect to the server. Please check that Flask is running."
            );

        } finally {
            setIsResending(false);
        }
    }


    return (
        <main className="otp-page">
            <div className="otp-card">
                <div className="otp-icon">
                    <MailCheck size={40} />
                </div>

                <h1>Verify Your Email</h1>

                <p className="otp-description">
                    Enter the 6-digit verification code sent to your
                    registered email address.
                </p>

                <p className="otp-email">
                    {email || "Your registered Gmail address"}
                </p>

                <form onSubmit={handleVerify}>
                    <label htmlFor="otp">Verification Code</label>

                    <input
                        id="otp"
                        className="otp-input"
                        type="text"
                        inputMode="numeric"
                        autoComplete="one-time-code"
                        maxLength={6}
                        value={otp}
                        onChange={(event) => {
                            setOtp(event.target.value.replace(/\D/g, ""));
                            setError("");
                            setMessage("");
                        }}
                        placeholder="Enter 6-digit OTP"
                        disabled={isVerifying || isResending || isVerified}
                        required
                    />

                    {error && (
                        <p className="otp-error" role="alert">{error}</p>
                    )}

                    {message && (
                        <p className="otp-message" role="status">{message}</p>
                    )}

                    <button
                        type="submit"
                        className="otp-verify"
                        disabled={isVerifying || isResending || isVerified}
                    >
                        <ShieldCheck size={18} />
                        {isVerified
                            ? "Verified"
                            : isVerifying
                                ? "Verifying..."
                                : "Verify & Proceed"}
                    </button>
                </form>

                <p className="otp-resend-text">
                    Didn't receive the code?
                </p>

                <button
                    type="button"
                    className="otp-resend"
                    onClick={handleResend}
                    disabled={isResending || isVerifying || isVerified || retryAfter > 0}
                >
                    {isResending
                        ? "Sending OTP..."
                        : retryAfter > 0
                            ? `Resend available in ${retryAfter}s`
                            : "Resend OTP"}
                </button>

                <Link to="/signup" className="otp-back">
                    <ArrowLeft size={17} />
                    Back to Sign Up
                </Link>

                <p className="otp-footer">
                    University Student Support Portal
                </p>
            </div>
        </main>
    );
}
