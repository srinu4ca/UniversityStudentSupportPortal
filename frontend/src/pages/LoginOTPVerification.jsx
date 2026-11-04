
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { MailCheck, ArrowLeft, ShieldCheck } from "lucide-react";
import "./OTPVerification.css";

export default function LoginOTPVerification() {
    const location = useLocation();
    const navigate = useNavigate();

    const email = location.state?.email || "";

    const [otp, setOtp] = useState("");
    const [error, setError] = useState("");
    const [isVerifying, setIsVerifying] = useState(false);

    async function handleVerify(event) {
        event.preventDefault();
        setError("");

        if (isVerifying) return;

        if (!/^\d{6}$/.test(otp)) {
            setError("Please enter a valid 6-digit OTP.");
            return;
        }

        setIsVerifying(true);

        try {
            const response = await fetch(
                "http://localhost:5000/api/auth/verify-login-otp",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    credentials: "include",
                    body: JSON.stringify({ otp }),
                }
            );

            const result = await response.json();

            if (!response.ok) {
                setError(
                    result.message ||
                    "Login OTP verification failed."
                );
                return;
            }

            // Confirm that Flask has created an authenticated
            // student session before navigating to the dashboard.
            const sessionResponse = await fetch(
                "http://localhost:5000/api/auth/session",
                { credentials: "include" }
            );

            if (!sessionResponse.ok) {
                setError("Session verification failed. Please log in again.");
                return;
            }

            const sessionData = await sessionResponse.json();

            if (
                sessionData.authenticated !== true ||
                sessionData.user?.role !== "student"
            ) {
                setError("A valid student session was not established.");
                return;
            }

            setOtp("");
            navigate("/student-dashboard", { replace: true });

        } catch (error) {
            console.error("Login OTP verification failed:", error);
            setError(
                "Unable to connect to the server. Please check that Flask is running."
            );
        } finally {
            setIsVerifying(false);
        }
    }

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
                                event.target.value.replace(/\D/g, "")
                            );
                            setError("");
                        }}
                        placeholder="Enter 6-digit OTP"
                        required
                    />

                    {error && (
                        <p className="otp-error" role="alert">
                            {error}
                        </p>
                    )}

                    <button
                        type="submit"
                        className="otp-verify"
                        disabled={isVerifying}
                    >
                        <ShieldCheck size={18} />
                        {isVerifying
                            ? "Verifying..."
                            : "Verify & Login"}
                    </button>
                </form>

                <p className="otp-resend-text">
                    Didn't receive the code?
                    Return to login to request a new one.
                </p>

                <Link to="/" className="otp-back">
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
