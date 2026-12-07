import { secureFetch } from "./services/secureApi.js";
import AdminDashboard from "./components/AdminDashboard";
import StaffDashboard from "./components/StaffDashboard";

import LoginOTPVerification from "./pages/LoginOTPVerification";
import StudentDashboard from "./components/StudentDashboard";
import OTPVerification from "./pages/OTPVerification";
import Signup from "./pages/Signup";
import { useState } from "react";
import {
    BrowserRouter,
    Link,
    Route,
    Routes,
    useNavigate,
} from "react-router-dom";
import {
    GraduationCap,
    Eye,
    EyeOff,
    Mail,
    LockKeyhole,
    CircleHelp,
    Laptop,
    BookOpen,
} from "lucide-react";
import "./App.css";
import SubmitSupportRequest from "./pages/SubmitSupportRequest";
import MyRequests from "./pages/MyRequests";
import RequestDetails from "./pages/RequestDetails";

function LoginPage() {
    const [username, setUsername] = useState("");
    const [password, setPassword] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [message, setMessage] = useState("");
    const navigate = useNavigate();
    const [isLoggingIn, setIsLoggingIn] = useState(false);


    async function handleLogin(event) {
        event.preventDefault();
        setMessage("");

        const email = username.trim().toLowerCase();

        if (!email || !password) {
            setMessage("Please enter your email and password.");
            return;
        }

        if (isLoggingIn) {
            return;
        }

        setIsLoggingIn(true);

        try {
            const response = await secureFetch(
                "http://localhost:5000/api/auth/login",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    credentials: "include",
                    body: JSON.stringify({
                        email: email,
                        password: password,
                    }),
                }
            );

            const result = await response.json().catch(() => null);

            if (response.status === 429) {
                setMessage(
                    result?.message ||
                    "Too many requests. Please wait before trying again."
                );
                return;
            }

            if (!response.ok) {
                setMessage(
                    result?.message ||
                    "Login failed. Please try again."
                );
                return;
            }

            if (!result) {
                setMessage(
                    "Unexpected server response. Please try again later."
                );
                return;
            }

            if (result.status !== "otp_required") {
                setMessage(
                    "Unexpected login response. Login was not completed."
                );
                return;
            }

            setPassword("");

            navigate("/login-otp", {
                replace: true,
                state: {
                    email: email,
                },
            });

        } catch (error) {
            console.error("Login request failed:", error);

            setMessage(
                "Unable to connect to the server. Please check that Flask is running."
            );

        } finally {
            setIsLoggingIn(false);
        }
    }


    return (
        <main className="login-layout">
            <section className="login-left">
                <div className="login-container">
                    <div className="brand">
                        <GraduationCap size={34} />
                        <span>University Student Support Portal</span>
                    </div>

                    <div className="login-heading">
                        <h1>Welcome Back</h1>
                        <p>Sign in to access your university support portal.</p>
                    </div>

                    <form onSubmit={handleLogin} className="login-form">
                        <label htmlFor="username">Username</label>
                        <div className="input-wrapper">
                            <Mail size={19} />
                            <input
                                id="username"
                                type="text"
                                placeholder="Enter your username or email"
                                autoComplete="username"
                                value={username}
                                onChange={(event) => setUsername(event.target.value)}
                                required
                            />
                        </div>

                        <label htmlFor="password">Password</label>
                        <div className="input-wrapper">
                            <LockKeyhole size={19} />
                            <input
                                id="password"
                                type={showPassword ? "text" : "password"}
                                placeholder="Enter your password"
                                autoComplete="current-password"
                                value={password}
                                onChange={(event) => setPassword(event.target.value)}
                                required
                            />
                            <button
                                type="button"
                                className="password-toggle"
                                aria-label={showPassword ? "Hide password" : "Show password"}
                                onClick={() => setShowPassword(!showPassword)}
                            >
                                {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
                            </button>
                        </div>

                        <div className="forgot-link">
                            <Link to="/forgot-password">Forgot Password?</Link>
                        </div>

                        {message && (
                            <p className="form-message" role="status">
                                {message}
                            </p>
                        )}

                        <button
                            type="submit"
                            className="login-button"
                            disabled={isLoggingIn}
                        >
                            {isLoggingIn ? "Logging in..." : "Login"}
                        </button>
                    </form>

                    <p className="signup-text">
                        Don't have an account? <Link to="/signup">Sign Up</Link>
                    </p>

                    <p className="login-footer">
                        © 2026 University Student Support Portal
                    </p>
                </div>
            </section>

            <section className="login-right">
                <div className="welcome-content">
                    <div className="welcome-icon">
                        <CircleHelp size={48} strokeWidth={1.5} />
                    </div>

                    <h2>Welcome to the University Student Support Portal</h2>

                    <p>
                        Your dedicated space for academic, financial, wellbeing,
                        disability, accommodation and general support.
                    </p>

                    <div className="student-art" aria-hidden="true">
                        <div className="art-student">
                            <BookOpen size={75} strokeWidth={1.4} />
                            <Laptop size={135} strokeWidth={1.4} />
                        </div>
                        <CircleHelp size={75} strokeWidth={1.3} />
                        <div className="art-student">
                            <GraduationCap size={75} strokeWidth={1.4} />
                            <Laptop size={135} strokeWidth={1.4} />
                        </div>
                    </div>

                    <p className="welcome-tagline">
                        We're here to support your university journey.
                    </p>
                </div>
            </section>
        </main>
    );
}

function PlaceholderPage({ title }) {
    return (
        <main className="placeholder-page">
            <div className="placeholder-card">
                <GraduationCap size={42} color="#800020" />
                <h1>{title}</h1>
                <p>We'll build this page in the next development stage.</p>
                <Link to="/" className="login-button">
                    Back to Login
                </Link>
            </div>
        </main>
    );
}

function App() {
    return (
        <BrowserRouter>
            <Routes>
                <Route path="/" element={<LoginPage />} />
                <Route
                    path="/student-dashboard"
                    element={<StudentDashboard />}
                />
                <Route path="/student/notifications" element={<StudentDashboard />} />
                <Route path="/student/profile" element={<StudentDashboard />} />
                <Route path="/admin-dashboard" element={<AdminDashboard />} />
                <Route path="/staff-dashboard" element={<StaffDashboard />} />
                <Route path="/staff/requests/:reference" element={<StaffDashboard />} />
                <Route path="/signup" element={<Signup />} />
                <Route
                    path="/otp-verification"
                    element={<OTPVerification />}
                />
                <Route
                    path="/forgot-password"
                    element={<PlaceholderPage title="Forgot Password" />}
                />
                <Route
                    path="/student/requests/new"
                    element={<SubmitSupportRequest />}
                />

                <Route
                    path="/student/requests"
                    element={<MyRequests />}
                />

                <Route
                    path="/student/requests/:reference"
                    element={<RequestDetails />}
                />

                <Route path="*" element={<PlaceholderPage title="Page Not Found" />} />
                <Route
                    path="/login-otp"
                    element={<LoginOTPVerification />}
                />
            </Routes>
        </BrowserRouter>
    );
}

export default App;
