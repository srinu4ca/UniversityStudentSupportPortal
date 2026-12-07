import { secureFetch } from "../services/secureApi.js";

import { useEffect, useState } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import {
    GraduationCap, House, Handshake, ClipboardList,
    Bell, CircleUserRound, LogOut, ChevronRight,
    PlusCircle, UserRoundPen,
    MessageCircleQuestion, ArrowRight
} from "lucide-react";
import {
    getSession,
    getStudentProfile,
    getSupportCategories,
    getSupportRequests,
} from "../services/studentApi";
import academicIllustration from "../assets/support-services/academic.svg";
import financialIllustration from "../assets/support-services/financial.svg";
import wellbeingIllustration from "../assets/support-services/wellbeing.svg";
import disabilityIllustration from "../assets/support-services/disability.svg";
import accommodationIllustration from "../assets/support-services/accommodation.svg";
import otherIllustration from "../assets/support-services/other.svg";
import "./StudentDashboard.css";
import StudentNotifications from "./StudentNotifications";
import { getNotificationSummary } from "../services/studentApi";
import StudentProfileEditor from "./StudentProfileEditor";

const requestStatusLabel = (status) => status === "New" ? "Open" : status;


/**
 * Presentation settings for known support categories.
 *
 * Category names, descriptions, IDs and contact emails
 * are retrieved dynamically from SQL Server.
 */
const SERVICE_PRESENTATION = new Map([
    ["academic", {
        illustration: academicIllustration,
        color: "pink",
    }],
    ["financial", {
        illustration: financialIllustration,
        color: "yellow",
    }],
    ["wellbeing", {
        illustration: wellbeingIllustration,
        color: "pink",
    }],
    ["disability", {
        illustration: disabilityIllustration,
        color: "purple",
    }],
    ["accommodation", {
        illustration: accommodationIllustration,
        color: "green",
    }],
    ["other", {
        illustration: otherIllustration,
        color: "blue",
    }],
]);

/**
 * Default presentation for newly introduced categories.
 */
const DEFAULT_SERVICE_PRESENTATION = {
    illustration: otherIllustration,
    color: "blue",
};


// Approved dashboard display limit; actual records come from the API.
const RECENT_REQUEST_LIMIT = 3;
const REQUEST_ID_PATTERN = /^SR-[A-F0-9]{32}$/;
const STATUS_CLASSES = Object.freeze({
    "New": "new",
    "In Progress": "in-progress",
    "Awaiting Student": "awaiting-student",
    "Closed": "closed",
});

function formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return new Intl.DateTimeFormat("en-GB", {
        day: "2-digit", month: "short", year: "numeric",
    }).format(date);
}

function getStatusClass(status) {
    return Object.hasOwn(STATUS_CLASSES, status)
        ? STATUS_CLASSES[status] : "unknown";
}

const menuItems = [
    { label: "Home", icon: House },
    { label: "Support Services", icon: Handshake },
    { label: "My Requests", icon: ClipboardList },
    { label: "Notifications", icon: Bell },
    { label: "My Profile", icon: CircleUserRound }
];

export default function StudentDashboard() {
    const navigate = useNavigate();
    const pathname = useLocation().pathname;
    const isProfile = pathname === "/student/profile";
    const isNotifications = pathname === "/student/notifications";
    const activePage = isNotifications ? "Notifications" : isProfile ? "My Profile" : "Home";
    const [unread, setUnread] = useState(null);

    const [student, setStudent] = useState(null);
    const [studentProfile, setStudentProfile] = useState(null);

    const [services, setServices] = useState([]);

    const [loadingServices, setLoadingServices] =
        useState(true);

    const [servicesError, setServicesError] =
        useState("");

    const [servicesReloadKey, setServicesReloadKey] =
        useState(0);


    const [recentRequests, setRecentRequests] = useState([]);
    const [loadingRequests, setLoadingRequests] = useState(true);
    const [requestsError, setRequestsError] = useState("");
    const [requestsReloadKey, setRequestsReloadKey] = useState(0);

    const [checkingSession, setCheckingSession] = useState(true);
    const [error, setError] = useState("");
    const [loggingOut, setLoggingOut] = useState(false);


    /**
     * Verify the authenticated student session and retrieve
     * the student's own profile from SQL Server.
     */
    useEffect(() => {

        const controller = new AbortController();

        async function loadStudentIdentity() {

            setCheckingSession(true);
            setError("");

            setStudent(null);
            setStudentProfile(null);

            try {

                // Verify authentication and student role.
                const authenticatedStudent =
                    await getSession(controller.signal);

                if (controller.signal.aborted) {
                    return;
                }

                // Retrieve the authenticated student's profile.
                const profile =
                    await getStudentProfile(controller.signal);

                if (controller.signal.aborted) {
                    return;
                }

                // Validate the required profile name fields.
                if (
                    typeof profile.first_name !== "string" ||
                    !profile.first_name.trim() ||
                    typeof profile.last_name !== "string" ||
                    !profile.last_name.trim() ||
                    (
                        profile.middle_name !== null &&
                        typeof profile.middle_name !== "string"
                    )
                ) {
                    throw new Error(
                        "Unable to read your student profile."
                    );
                }

                setStudent(authenticatedStudent);
                setStudentProfile(profile);

            } catch (error) {

                if (
                    controller.signal.aborted ||
                    error.name === "AbortError"
                ) {
                    return;
                }

                if (
                    error.status === 401 ||
                    error.status === 403
                ) {

                    navigate("/", { replace: true });
                    return;
                }

                setError(
                    error.message ||
                    "Unable to load your student profile."
                );

            } finally {

                if (!controller.signal.aborted) {
                    setCheckingSession(false);
                }
            }
        }

        loadStudentIdentity();

        return () => controller.abort();

    }, [navigate]);


    /**
     * Retrieve active support categories after successful
     * student authentication and profile verification.
     */
    useEffect(() => {

        if (!student || !studentProfile) {
            return;
        }

        const controller = new AbortController();

        async function loadSupportServices() {

            setLoadingServices(true);
            setServicesError("");
            setServices([]);

            try {

                const categories =
                    await getSupportCategories(
                        controller.signal
                    );

                if (controller.signal.aborted) {
                    return;
                }

                // Validate the expected category response.
                const validCategories = categories.every(
                    (category) =>
                        category !== null &&
                        typeof category === "object" &&
                        Number.isSafeInteger(category.id) &&
                        category.id > 0 &&
                        typeof category.name === "string" &&
                        category.name.trim().length > 0 &&
                        (
                            category.description === null ||
                            typeof category.description === "string"
                        ) &&
                        (
                            category.contact_email === null ||
                            typeof category.contact_email === "string"
                        )
                );

                const uniqueCategoryIds = new Set(
                    categories.map((category) => category?.id)
                );

                if (
                    !validCategories ||
                    uniqueCategoryIds.size !== categories.length
                ) {
                    throw new Error(
                        "Unable to read support category information."
                    );
                }

                setServices(categories);

            } catch (error) {

                if (
                    controller.signal.aborted ||
                    error.name === "AbortError"
                ) {
                    return;
                }

                if (
                    error.status === 401 ||
                    error.status === 403
                ) {
                    navigate("/", { replace: true });
                    return;
                }

                setServicesError(
                    error.message ||
                    "Unable to load support services."
                );

            } finally {

                if (!controller.signal.aborted) {
                    setLoadingServices(false);
                }
            }
        }

        loadSupportServices();

        return () => controller.abort();

    }, [
        student,
        studentProfile,
        servicesReloadKey,
        navigate,
    ]);


    /** Retrieve only the authenticated student's recent requests. */
    useEffect(() => {
        if (!student || !studentProfile) return;
        const controller = new AbortController();

        async function loadRecentRequests() {
            setLoadingRequests(true);
            setRequestsError("");
            setRecentRequests([]);
            try {
                const result = await getSupportRequests({
                    page: 1,
                    perPage: RECENT_REQUEST_LIMIT,
                    signal: controller.signal,
                });
                if (controller.signal.aborted) return;

                if (
                    !Array.isArray(result?.requests) ||
                    !result?.pagination ||
                    result.pagination.page !== 1 ||
                    result.pagination.per_page !== RECENT_REQUEST_LIMIT ||
                    !Number.isSafeInteger(result.pagination.total) ||
                    result.pagination.total < 0 ||
                    result.requests.length !== Math.min(
                        RECENT_REQUEST_LIMIT, result.pagination.total
                    )
                ) {
                    throw new Error("Unable to read your recent support requests.");
                }

                const validRequests = result.requests.every((item) =>
                    item !== null && typeof item === "object" &&
                    typeof item.request_reference === "string" &&
                    REQUEST_ID_PATTERN.test(item.request_reference) &&
                    typeof item.category === "string" && item.category.trim().length > 0 &&
                    typeof item.subject === "string" && item.subject.trim().length > 0 &&
                    typeof item.status === "string" && item.status.trim().length > 0 &&
                    typeof item.updated_at === "string" &&
                    !Number.isNaN(Date.parse(item.updated_at)) &&
                    item.is_archived === false
                );
                const uniqueRequestIds = new Set(
                    result.requests.map((item) => item?.request_reference)
                );
                if (!validRequests || uniqueRequestIds.size !== result.requests.length) {
                    throw new Error("Unable to read your recent support requests.");
                }
                setRecentRequests(result.requests);
            } catch (error) {
                if (controller.signal.aborted || error.name === "AbortError") return;
                if (error.status === 401 || error.status === 403) {
                    navigate("/", { replace: true });
                    return;
                }
                setRequestsError(error.message || "Unable to load your recent support requests.");
            } finally {
                if (!controller.signal.aborted) setLoadingRequests(false);
            }
        }

        loadRecentRequests();
        return () => controller.abort();
    }, [student, studentProfile, requestsReloadKey, navigate]);

    useEffect(() => {
        if (!student || loggingOut) return;
        const controller = new AbortController();
        let busy = false;
        async function refresh() {
            if (busy) return;
            busy = true;
            try {
                const data = await getNotificationSummary(controller.signal);
                if (!controller.signal.aborted) setUnread(data.summary.unread);
            } catch (err) {
                if (!controller.signal.aborted) {
                    setUnread(null);
                    if ([401,403].includes(err.status)) navigate("/", {replace:true});
                }
            } finally { busy = false; }
        }
        refresh();
        const timer = setInterval(refresh, 30000);
        return () => { clearInterval(timer); controller.abort(); };
    }, [student, loggingOut, pathname, navigate]);

    async function handleLogout() {
        if (loggingOut) return;

        setLoggingOut(true);
        setError("");

        try {
            const response = await secureFetch(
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
        return (
            <div
                className="dashboard-loading"
                role="status"
            >
                Loading your student dashboard...
            </div>
        );
    }

    if (!student || !studentProfile) {
        return (
            <div className="dashboard-loading">
                <p>{error || "You are not signed in."}</p>
                <button onClick={() => navigate("/")}>Back to Login</button>
            </div>
        );
    }

    /**
    * Construct the student's full name using
    * the authenticated profile information.
    *
    * Middle name is optional.
    */
    const displayName = [
        studentProfile.first_name,
        studentProfile.middle_name,
        studentProfile.last_name,
    ]
        .filter(
            (name) =>
                typeof name === "string" &&
                name.trim().length > 0
        )
        .map((name) => name.trim())
        .join(" ");

    function handleNavigation(label) {
        switch (label) {
            case "Notifications":
                navigate("/student/notifications");
                break;
            case "My Profile":
                navigate("/student/profile");
                break;
            case "Home":
                if (isProfile || isNotifications) { navigate("/student-dashboard"); break; }
                window.scrollTo({ top: 0, behavior: "instant" });
                break;
            case "Support Services": {
                if (isProfile || isNotifications) { navigate("/student-dashboard"); break; }
                const section = document.getElementById("support-services");
                if (section) {
                    // Focus the section even when the entire dashboard fits onscreen.
                    section.focus({ preventScroll: true });
                    section.scrollIntoView({ block: "start", behavior: "auto" });
                }
                break;
            }
            case "My Requests":
                navigate("/student/requests");
                break;
            default:
                handleComingSoon(label);
        }
    }

    function handleComingSoon(feature) {
        window.alert(`${feature} will be connected in the next development stage.`);
    }

    return (
        <div className="student-dashboard">
            <aside className="dashboard-sidebar">
                <div className="dashboard-brand">
                    <GraduationCap size={38} />
                    <span>University Student Support</span>
                </div>

                <nav className="dashboard-navigation" aria-label="Student navigation">
                    {menuItems.map((item) => {
                        const Icon = item.icon;

                        return (
                            <button
                                key={item.label}
                                className={`dashboard-nav-item ${item.label === activePage ? "active" : ""}`}
                                type="button"
                                aria-current={item.label === activePage ? "page" : undefined}
                                onClick={() => handleNavigation(item.label)}
                            >
                                <Icon size={22} />
                                <span>{item.label}</span>
                                {item.label === "Notifications" && unread > 0 && <span className="notification-count" aria-label={`${unread} unread notifications`}>{unread > 99 ? "99+" : unread}</span>}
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
                    <h2>{activePage}</h2>

                    <div className="dashboard-account">
                        <button
                            className="dashboard-icon-button"
                            aria-label="Notifications"
                            onClick={() => navigate("/student/notifications")}
                        >
                            <Bell size={23} />
                        </button>

                        <div className="dashboard-avatar">
                            {displayName.charAt(0).toUpperCase()}
                        </div>
                        <span>{displayName}</span>
                    </div>
                </header>

                {isNotifications ? <StudentNotifications onUnread={setUnread} /> : isProfile ? <StudentProfileEditor profile={studentProfile} onSaved={setStudentProfile} /> : <div className="dashboard-content">
                    <section className="dashboard-welcome">
                        <div className="dashboard-welcome-copy">
                            <h1>Welcome, {displayName}!</h1>
                            <p>
                                Access university support services, submit a request,
                                and track your existing requests all in one place.
                            </p>

                            <button
                                className="dashboard-primary-button"
                                onClick={() => navigate("/student/requests/new")}
                            >
                                <PlusCircle size={20} />
                                Submit a Support Request
                            </button>
                        </div>

                        <div className="dashboard-welcome-art" aria-hidden="true">
                            <svg viewBox="0 0 144 84" focusable="false">
                                <path d="M37 37h70v24c-11 14-59 14-70 0Z" fill="#68001c" />
                                <path d="M37 37h70v13L72 65 37 50Z" fill="#510016" />
                                <path d="m5 33 67 27 67-27v-5L72 2 5 28Z" fill="#68001c" />
                                <path d="M5 28 72 2l67 26-67 27Z" fill="#940d36" />
                                <path d="M72 27c15 2 32 6 48 12v21" fill="none" stroke="#f5be54" strokeWidth="3" strokeLinecap="round" />
                                <circle cx="72" cy="27" r="3" fill="#f5be54" />
                                <path d="M120 57q-5 0-5 7l-2 13q7 4 14 0l-2-13q0-7-5-7Z" fill="#f5be54" />
                            </svg>
                        </div>
                    </section>


                    <section
                        className="dashboard-section"
                        id="support-services"
                        tabIndex={-1}
                        aria-labelledby="support-services-heading"
                    >
                        <div className="dashboard-section-heading">
                            <h2 id="support-services-heading">
                                Support Services
                            </h2>
                        </div>

                        {loadingServices && (
                            <p role="status">
                                Loading support services...
                            </p>
                        )}

                        {!loadingServices && servicesError && (
                            <div className="dashboard-panel">

                                <p
                                    className="dashboard-error"
                                    role="alert"
                                >
                                    {servicesError}
                                </p>

                                <button
                                    type="button"
                                    className="dashboard-primary-button"
                                    onClick={() => {
                                        setLoadingServices(true);
                                        setServicesError("");
                                        setServicesReloadKey(
                                            (value) => value + 1
                                        );
                                    }}
                                >
                                    Try Again
                                </button>

                            </div>
                        )}

                        {!loadingServices &&
                            !servicesError &&
                            services.length === 0 && (

                                <div
                                    className="dashboard-panel"
                                    role="status"
                                >
                                    No support services are currently
                                    available.
                                </div>
                            )}

                        {!loadingServices &&
                            !servicesError &&
                            services.length > 0 && (

                                <div className="dashboard-services-grid">

                                    {services.map((service) => {

                                        const presentation =
                                            SERVICE_PRESENTATION.get(
                                                service.name.trim().toLowerCase()
                                            ) ||
                                            DEFAULT_SERVICE_PRESENTATION;

                                        const description =
                                            service.description?.trim() ||
                                            "Service description not available.";

                                        return (

                                            <button
                                                type="button"
                                                key={service.id}
                                                className={`dashboard-service-card dashboard-service-card--${presentation.color}`}
                                                onClick={() =>
                                                    navigate(
                                                        "/student/requests/new?" +
                                                        new URLSearchParams({
                                                            category: String(service.id),
                                                        }).toString()
                                                    )
                                                }
                                            >

                                                <span
                                                    className={
                                                        `dashboard-service-icon ${presentation.color}`
                                                    }
                                                >
                                                    <img
                                                        src={presentation.illustration}
                                                        alt=""
                                                        aria-hidden="true"
                                                        className="dashboard-service-illustration"
                                                    />
                                                </span>

                                                <span className="dashboard-service-details">

                                                    <strong>
                                                        {service.name}
                                                    </strong>

                                                    <span>
                                                        {description}
                                                    </span>

                                                </span>

                                                <ChevronRight
                                                    className="dashboard-service-arrow"
                                                    size={20}
                                                    aria-hidden="true"
                                                />

                                            </button>
                                        );
                                    })}

                                </div>
                            )}

                    </section>


                    <div className="dashboard-bottom-grid">
                        <section className="dashboard-panel" id="recent-requests"
                            aria-labelledby="recent-requests-heading">
                            <div className="dashboard-section-heading">
                                <h2 id="recent-requests-heading">My Requests</h2>
                                <button type="button" className="dashboard-text-link"
                                    onClick={() => navigate("/student/requests")}>
                                    View All Requests <ArrowRight size={17} aria-hidden="true" />
                                </button>
                            </div>

                            {loadingRequests && (
                                <p role="status">Loading your recent support requests...</p>
                            )}
                            {!loadingRequests && requestsError && (
                                <div>
                                    <p className="dashboard-error" role="alert">{requestsError}</p>
                                    <button type="button" className="dashboard-primary-button"
                                        onClick={() => {
                                            setLoadingRequests(true);
                                            setRequestsError("");
                                            setRequestsReloadKey((value) => value + 1);
                                        }}>
                                        Try Again
                                    </button>
                                </div>
                            )}
                            {!loadingRequests && !requestsError && recentRequests.length === 0 && (
                                <p role="status">You do not currently have any support requests to display.</p>
                            )}
                            {!loadingRequests && !requestsError && recentRequests.length > 0 && (
                                <div className="dashboard-table-scroll" tabIndex={0}
                                    role="region" aria-label="Recent support requests">
                                    <table className="dashboard-requests-table">
                                        <thead>
                                            <tr>
                                                <th scope="col">Request ID</th>
                                                <th scope="col">Category</th>
                                                <th scope="col">Subject</th>
                                                <th scope="col">Status</th>
                                                <th scope="col">Last Updated</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {recentRequests.map((item) => (
                                                <tr key={item.request_reference}>
                                                    <td>
                                                        <Link
                                                            to={"/student/requests/" + encodeURIComponent(item.request_reference)}
                                                            className="dashboard-request-link"
                                                            aria-label={"View request " + item.request_reference}>
                                                            {item.request_reference}
                                                        </Link>
                                                    </td>
                                                    <td>{item.category}</td>
                                                    <td>{item.subject}</td>
                                                    <td>
                                                        <span className={"dashboard-status " + getStatusClass(item.status)}>
                                                            {requestStatusLabel(item.status)}
                                                        </span>
                                                    </td>
                                                    <td>{formatDate(item.updated_at)}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </section>

                        <section className="dashboard-panel">
                            <h2>Quick Actions</h2>

                            <div className="dashboard-actions-grid">
                                <button onClick={() => navigate("/student/profile")}>
                                    <UserRoundPen size={34} />
                                    <span>Update My Profile</span>
                                </button>

                                <button type="button" onClick={() => navigate("/student/requests")}>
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
                </div>}
                {isProfile && error && <p role="alert" className="dashboard-error">{error}</p>}
            </div>
        </div>
    );
}
