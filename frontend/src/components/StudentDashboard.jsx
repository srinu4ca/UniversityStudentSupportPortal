
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
    GraduationCap, House, Handshake, ClipboardList,
    Bell, CircleUserRound, LogOut, ChevronRight,
    BookOpen, Wallet, HeartPulse, Accessibility,
    CircleHelp, Mail, PlusCircle, UserRoundPen,
    MessageCircleQuestion, ArrowRight
} from "lucide-react";
import "./StudentDashboard.css";

const services = [
    {
        name: "Academic",
        description: "Get support with your studies, assessments, and academic progress.",
        email: "academic-support@university.edu",
        icon: BookOpen,
        color: "pink"
    },
    {
        name: "Financial",
        description: "Enquiries about fees, scholarships, financial aid, and funding support.",
        email: "financial-support@university.edu",
        icon: Wallet,
        color: "yellow"
    },
    {
        name: "Wellbeing",
        description: "Support for your mental health, wellness, and overall wellbeing.",
        email: "wellbeing-support@university.edu",
        icon: HeartPulse,
        color: "pink"
    },
    {
        name: "Disability",
        description: "Assistance, reasonable adjustments, and inclusive learning support.",
        email: "disability-support@university.edu",
        icon: Accessibility,
        color: "purple"
    },
    {
        name: "Accommodation",
        description: "Guidance and support for university accommodation and housing needs.",
        email: "accommodation-support@university.edu",
        icon: House,
        color: "green"
    },
    {
        name: "Other",
        description: "General enquiries and other student support concerns.",
        email: "student-support@university.edu",
        icon: CircleHelp,
        color: "blue"
    }
];

// Temporary sample records until we connect the requests API.
const sampleRequests = [
    {
        id: "REQ-2026-0142",
        category: "Academic",
        subject: "Extension Request",
        status: "In Progress",
        updated: "Oct 28, 2026"
    },
    {
        id: "REQ-2026-0137",
        category: "Accommodation",
        subject: "Housing Inquiry",
        status: "Open",
        updated: "Oct 26, 2026"
    },
    {
        id: "REQ-2026-0129",
        category: "Wellbeing",
        subject: "Counselling Support",
        status: "Resolved",
        updated: "Oct 20, 2026"
    }
];

const menuItems = [
    { label: "Home", icon: House },
    { label: "Support Services", icon: Handshake },
    { label: "My Requests", icon: ClipboardList },
    { label: "Notifications", icon: Bell },
    { label: "My Profile", icon: CircleUserRound }
];

export default function StudentDashboard() {
    const navigate = useNavigate();

    const [student, setStudent] = useState(null);
    const [checkingSession, setCheckingSession] = useState(true);
    const [error, setError] = useState("");
    const [loggingOut, setLoggingOut] = useState(false);

    useEffect(() => {
        let active = true;

        async function checkSession() {
            try {
                const response = await fetch(
                    "http://localhost:5000/api/auth/session",
                    { credentials: "include" }
                );

                if (response.status === 401 || response.status === 403) {
                    navigate("/", { replace: true });
                    return;
                }

                if (!response.ok) {
                    throw new Error("Session verification failed");
                }

                const result = await response.json();

                if (
                    !result.authenticated ||
                    result.user?.role !== "student"
                ) {
                    navigate("/", { replace: true });
                    return;
                }

                if (active) {
                    setStudent(result.user);
                }
            } catch (err) {
                console.error(err);
                if (active) {
                    setError("Unable to verify your session.");
                }
            } finally {
                if (active) {
                    setCheckingSession(false);
                }
            }
        }

        checkSession();

        return () => {
            active = false;
        };
    }, [navigate]);

    async function handleLogout() {
        if (loggingOut) return;

        setLoggingOut(true);
        setError("");

        try {
            const response = await fetch(
                "http://localhost:5000/api/auth/logout",
                {
                    method: "POST",
                    credentials: "include"
                }
            );

            if (!response.ok) {
                throw new Error("Logout failed");
            }

            navigate("/", { replace: true });
        } catch (err) {
            console.error(err);
            setError("Unable to log out. Please try again.");
        } finally {
            setLoggingOut(false);
        }
    }

    if (checkingSession) {
        return <div className="dashboard-loading">Checking your session...</div>;
    }

    if (!student) {
        return (
            <div className="dashboard-loading">
                <p>{error || "You are not signed in."}</p>
                <button onClick={() => navigate("/")}>Back to Login</button>
            </div>
        );
    }

    // Until the session API returns a name, use a friendly fallback.
    const displayName =
        student.first_name ||
        student.name?.split(" ")[0] ||
        student.email?.split("@")[0] ||
        "Student";

    function handleComingSoon(feature) {
        window.alert(`${feature} will be connected in the next development stage.`);
    }

    return (
        <div className="student-dashboard">
            <aside className="dashboard-sidebar">
                <div className="dashboard-brand">
                    <GraduationCap size={38} />
                    <span>University<br />Student Support<br />Portal</span>
                </div>

                <nav className="dashboard-navigation" aria-label="Student navigation">
                    {menuItems.map((item) => {
                        const Icon = item.icon;

                        return (
                            <button
                                key={item.label}
                                className={`dashboard-nav-item ${item.label === "Home" ? "active" : ""}`}
                                onClick={() => {
                                    if (item.label !== "Home") {
                                        handleComingSoon(item.label);
                                    }
                                }}
                            >
                                <Icon size={22} />
                                <span>{item.label}</span>
                            </button>
                        );
                    })}
                </nav>

                <div className="dashboard-sidebar-footer">
                    <button
                        className="dashboard-nav-item"
                        onClick={handleLogout}
                        disabled={loggingOut}
                    >
                        <LogOut size={22} />
                        <span>{loggingOut ? "Logging out..." : "Logout"}</span>
                    </button>
                </div>
            </aside>

            <div className="dashboard-main">
                <header className="dashboard-topbar">
                    <h2>Home</h2>

                    <div className="dashboard-account">
                        <button
                            className="dashboard-icon-button"
                            aria-label="Notifications"
                            onClick={() => handleComingSoon("Notifications")}
                        >
                            <Bell size={23} />
                        </button>

                        <div className="dashboard-avatar">
                            {displayName.charAt(0).toUpperCase()}
                        </div>
                        <span>{displayName}</span>
                    </div>
                </header>

                <div className="dashboard-content">
                    <section className="dashboard-welcome">
                        <div className="dashboard-welcome-copy">
                            <h1>Welcome back, {displayName}!</h1>
                            <h2>How can we support you today?</h2>
                            <p>
                                Access university support services, submit a request,
                                and track your existing requests all in one place.
                            </p>

                            <button
                                className="dashboard-primary-button"
                                onClick={() => handleComingSoon("Submit a Support Request")}
                            >
                                <PlusCircle size={20} />
                                Submit a Support Request
                            </button>
                        </div>

                        <div className="dashboard-welcome-art" aria-hidden="true">
                            <GraduationCap size={100} strokeWidth={1.1} />
                        </div>
                    </section>

                    <section className="dashboard-section">
                        <div className="dashboard-section-heading">
                            <h2>Support Services</h2>
                            <button
                                className="dashboard-text-link"
                                onClick={() => handleComingSoon("Support Services")}
                            >
                                View All Services <ArrowRight size={17} />
                            </button>
                        </div>

                        <div className="dashboard-services-grid">
                            {services.map((service) => {
                                const Icon = service.icon;

                                return (
                                    <button
                                        key={service.name}
                                        className="dashboard-service-card"
                                        onClick={() => handleComingSoon(service.name)}
                                    >
                                        <span className={`dashboard-service-icon ${service.color}`}>
                                            <Icon size={30} />
                                        </span>

                                        <span className="dashboard-service-details">
                                            <strong>{service.name}</strong>
                                            <span>{service.description}</span>
                                            <span className="dashboard-service-email">
                                                <Mail size={16} />
                                                {service.email}
                                            </span>
                                        </span>

                                        <ChevronRight
                                            className="dashboard-service-arrow"
                                            size={20}
                                        />
                                    </button>
                                );
                            })}
                        </div>
                    </section>

                    <div className="dashboard-bottom-grid">
                        <section className="dashboard-panel">
                            <div className="dashboard-section-heading">
                                <h2>My Requests</h2>
                                <button
                                    className="dashboard-text-link"
                                    onClick={() => handleComingSoon("My Requests")}
                                >
                                    View All Requests <ArrowRight size={17} />
                                </button>
                            </div>

                            <div className="dashboard-table-scroll">
                                <table className="dashboard-requests-table">
                                    <thead>
                                        <tr>
                                            <th>Request ID</th>
                                            <th>Category</th>
                                            <th>Subject</th>
                                            <th>Status</th>
                                            <th>Last Updated</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {sampleRequests.map((request) => (
                                            <tr key={request.id}>
                                                <td>{request.id}</td>
                                                <td>{request.category}</td>
                                                <td>{request.subject}</td>
                                                <td>
                                                    <span className={`dashboard-status ${request.status.toLowerCase().replace(" ", "-")}`}>
                                                        {request.status}
                                                    </span>
                                                </td>
                                                <td>{request.updated}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </section>

                        <section className="dashboard-panel">
                            <h2>Quick Actions</h2>

                            <div className="dashboard-actions-grid">
                                <button onClick={() => handleComingSoon("Update My Profile")}>
                                    <UserRoundPen size={34} />
                                    <span>Update My Profile</span>
                                </button>

                                <button onClick={() => handleComingSoon("View My Requests")}>
                                    <ClipboardList size={34} />
                                    <span>View My Requests</span>
                                </button>

                                <button onClick={() => handleComingSoon("FAQ")}>
                                    <MessageCircleQuestion size={34} />
                                    <span>FAQ</span>
                                </button>
                            </div>
                        </section>
                    </div>

                    {error && <p role="alert" className="dashboard-error">{error}</p>}
                </div>
            </div>
        </div>
    );
}
