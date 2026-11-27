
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

        // Prevent duplicate verification requests.
        if (isVerifying) {
            return;
        }

        setError("");

        // Validate the OTP before contacting the backend.
        if (!/^\d{6}$/.test(otp)) {
            setError("Please enter a valid 6-digit OTP.");
            return;
        }

        setIsVerifying(true);

        try {
            // Verify the login OTP using the pending Flask session.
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

            // Safely parse the server response.
            const result = await response.json().catch(() => null);

            // Handle endpoint rate limiting.
            if (response.status === 429) {
                setError(
                    result?.message ||
                    "Too many verification requests. Please wait before trying again."
                );
                return;
            }

            // Handle incorrect, expired or exhausted OTPs.
            if (!response.ok) {
                setError(
                    result?.message ||
                    "Login OTP verification failed. Please try again."
                );
                return;
            }

            // Reject unexpected response formats.
            if (
                !result ||
                typeof result !== "object" ||
                Array.isArray(result)
            ) {
                setError(
                    "Unexpected server response. Please log in again."
                );
                return;
            }

            // Confirm that Flask has established an authenticated
            // student session before navigating to the dashboard.
            const sessionResponse = await fetch(
                "http://localhost:5000/api/auth/session",
                {
                    credentials: "include",
                }
            );

            const sessionData = await sessionResponse
                .json()
                .catch(() => null);

            if (sessionResponse.status === 429) {
                setError(
                    sessionData?.message ||
                    "Too many requests. Please wait before trying again."
                );
                return;
            }

            if (!sessionResponse.ok) {
                setError(
                    "Session verification failed. Please log in again."
                );
                return;
            }

            // Validate the authenticated session and student role.
            if (
                !sessionData ||
                sessionData.authenticated !== true ||
                sessionData.user?.role !== "student"
            ) {
                setError(
                    "A valid student session was not established. Please log in again."
                );
                return;
            }

            // Clear the OTP and open the protected dashboard.
            setOtp("");
            navigate("/student-dashboard", { replace: true });

        } catch (error) {
            console.error("Login verification request failed.");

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
                        disabled={isVerifying}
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
