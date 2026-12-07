
/**
 * Student support request history page.
 *
 * Retrieves the authenticated student's own support
 * requests using the reusable Student API.
 *
 * Authorisation and record ownership are independently
 * enforced by the Flask backend.
 */

import { useEffect, useState } from "react";

import {
    Link,
    useNavigate,
} from "react-router-dom";

import {
    ArrowLeft,
    GraduationCap,
    Plus,
    ClipboardList,
    ChevronLeft,
    ChevronRight,
    AlertCircle,
} from "lucide-react";

import {
    getSession,
    getSupportRequests,
} from "../services/studentApi";

import "./StudentRequests.css";

const requestStatusLabel = (status) => status === "New" ? "Open" : status;


const PAGE_SIZE = 5;

const STATUS_CLASSES = Object.freeze({
    "New": "new",
    "In Progress": "in-progress",
    "Awaiting Student": "awaiting-student",
    "Closed": "closed",
});


/**
 * Convert a server-provided UTC timestamp into
 * a readable date using the browser's local timezone.
 */
function formatDate(value) {

    if (!value) {
        return "—";
    }

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return "—";
    }

    return new Intl.DateTimeFormat("en-GB", {
        day: "2-digit",
        month: "short",
        year: "numeric",
    }).format(date);
}


/**
 * Map recognised case statuses to presentation classes.
 */
function getStatusClass(status) {

    return Object.hasOwn(STATUS_CLASSES, status)
        ? STATUS_CLASSES[status]
        : "unknown";
}


export default function MyRequests() {

    const navigate = useNavigate();

    const [requests, setRequests] = useState([]);
    const [pagination, setPagination] = useState(null);

    const [page, setPage] = useState(1);
    const [reloadKey, setReloadKey] = useState(0);

    const [isLoading, setIsLoading] = useState(true);
    const [loadError, setLoadError] = useState("");


    /**
     * Verify the student session and retrieve
     * the requested page of support requests.
     */
    useEffect(() => {

        const controller = new AbortController();

        async function loadRequests() {

            setIsLoading(true);
            setLoadError("");

            setRequests([]);
            setPagination(null);

            try {

                await getSession(controller.signal);

                const result = await getSupportRequests({
                    page: page,
                    perPage: PAGE_SIZE,
                    signal: controller.signal,
                });

                if (controller.signal.aborted) {
                    return;
                }

                if (
                    !Array.isArray(result?.requests) ||
                    result.requests.length > PAGE_SIZE ||
                    !result?.pagination ||
                    !Number.isInteger(result.pagination.total) ||
                    !Number.isInteger(result.pagination.pages) ||
                    result.pagination.total < 0 ||
                    result.pagination.pages < 0 ||
                    result.pagination.page !== page ||
                    result.pagination.per_page !== PAGE_SIZE ||
                    typeof result.pagination.has_prev !== "boolean" ||
                    typeof result.pagination.has_next !== "boolean"
                ) {
                    throw new Error(
                        "Unable to read the support request history."
                    );
                }

                // Recover if the requested page no longer exists.
                if (
                    page > 1 &&
                    page > result.pagination.pages
                ) {
                    setPage(
                        Math.max(1, result.pagination.pages)
                    );
                    return;
                }

                setRequests(result.requests);
                setPagination(result.pagination);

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

                setLoadError(
                    error.message ||
                    "Unable to load your support requests."
                );

            } finally {

                if (!controller.signal.aborted) {
                    setIsLoading(false);
                }
            }
        }

        loadRequests();

        return () => controller.abort();

    }, [navigate, page, reloadKey]);


    /**
     * Navigate to the previous or next available page.
     */
    function changePage(direction) {

        if (isLoading || !pagination) {
            return;
        }

        if (
            direction === -1 &&
            pagination.has_prev
        ) {
            setIsLoading(true);
            setPage((previous) => previous - 1);
        }

        if (
            direction === 1 &&
            pagination.has_next
        ) {
            setIsLoading(true);
            setPage((previous) => previous + 1);
        }
    }


    const firstRecord =
        pagination && requests.length > 0
            ? (pagination.page - 1) *
            pagination.per_page + 1
            : 0;

    const lastRecord =
        firstRecord > 0
            ? firstRecord + requests.length - 1
            : 0;


    return (

        <div className="student-request-page student-request-history-page">

            <header className="student-request-header">

                <GraduationCap size={34} />

                <span>
                    University Student Support
                </span>

            </header>

            <main className="student-request-container
                             student-request-list-container">

                <div className="student-request-list-heading">

                    <div className="student-request-heading">

                        <h1>My Requests</h1>

                        <p>
                            View and track the progress of
                            your support requests.
                        </p>

                    </div>

                    <Link
                        to="/student/requests/new"
                        className="student-request-primary"
                    >
                        <Plus size={19} />
                        Submit a Request
                    </Link>

                </div>


                {isLoading && (

                    <section
                        className="student-request-card"
                        role="status"
                    >
                        Loading your support requests...
                    </section>

                )}


                {!isLoading && loadError && (

                    <section className="student-request-card">

                        <div
                            className="student-request-alert"
                            role="alert"
                        >
                            <AlertCircle size={20} />

                            <span>{loadError}</span>

                        </div>

                        <button
                            type="button"
                            className="student-request-primary"
                            onClick={() =>
                                setReloadKey(
                                    (previous) => previous + 1
                                )
                            }
                        >
                            Try Again
                        </button>

                    </section>

                )}


                {!isLoading &&
                    !loadError &&
                    pagination &&
                    pagination.total === 0 && (

                        <section className="student-request-card
                                        student-request-empty">

                            <ClipboardList size={58} />

                            <h2>No Support Requests Yet</h2>

                            <p>
                                You do not currently have any
                                support requests to display.
                            </p>

                            <Link
                                to="/student/requests/new"
                                className="student-request-primary"
                            >
                                <Plus size={18} />
                                Submit Your First Request
                            </Link>

                        </section>

                    )}


                {!isLoading &&
                    !loadError &&
                    pagination &&
                    requests.length > 0 && (

                        <section className="student-request-card">

                            <div className="student-request-list-title">

                                <h2>My Support Requests</h2>

                                <span>
                                    {pagination.total}{" "}
                                    {pagination.total === 1
                                        ? "request"
                                        : "requests"}
                                </span>

                            </div>


                            <div
                                className="student-request-table-scroll"
                                tabIndex={0}
                                role="region"
                                aria-label="Support request history"
                            >

                                <table className="student-request-table">

                                    <thead>

                                        <tr>
                                            <th scope="col">
                                            Request ID
                                            </th>

                                            <th scope="col">
                                                Category / Subject
                                            </th>

                                            <th scope="col">
                                                Status
                                            </th>

                                            <th scope="col">
                                                Submitted
                                            </th>

                                            <th scope="col">
                                                Last Updated
                                            </th>

                                            <th scope="col">
                                                Action
                                            </th>
                                        </tr>

                                    </thead>

                                    <tbody>

                                        {requests.map((request) => (

                                            <tr
                                                key={
                                                    request.request_reference
                                                }
                                            >

                                                <td className="student-request-table-reference">

                                                    {request.request_reference}

                                                </td>

                                                <td>

                                                    <div className="student-request-table-category">
                                                        {request.category}
                                                    </div>

                                                    <div className="student-request-table-subject">
                                                        {request.subject}
                                                    </div>

                                                </td>

                                                <td>

                                                    <span
                                                        className={
                                                            "student-request-status " +
                                                            getStatusClass(
                                                                request.status
                                                            )
                                                        }
                                                    >
                                                        {requestStatusLabel(request.status)}
                                                    </span>

                                                </td>

                                                <td>
                                                    {formatDate(
                                                        request.created_at
                                                    )}
                                                </td>

                                                <td>
                                                    {formatDate(
                                                        request.updated_at
                                                    )}
                                                </td>

                                                <td>

                                                    <Link
                                                        to={
                                                            "/student/requests/" +
                                                            encodeURIComponent(
                                                                request.request_reference
                                                            )
                                                        }
                                                        className="student-request-view-link"
                                                        aria-label={
                                                            "View request " +
                                                            request.request_reference
                                                        }
                                                    >
                                                        View
                                                        <ChevronRight
                                                            size={16}
                                                        />
                                                    </Link>

                                                </td>

                                            </tr>

                                        ))}

                                    </tbody>

                                </table>

                            </div>


                            <div className="student-request-pagination">

                                <span aria-live="polite">
                                    Showing {firstRecord}–{lastRecord}
                                    {" "}of {pagination.total} requests
                                </span>

                                <nav
                                    className="student-request-pagination-controls"
                                    aria-label="Request history pagination"
                                >

                                    <button
                                        type="button"
                                        className="student-request-page-button"
                                        disabled={
                                            isLoading ||
                                            !pagination.has_prev
                                        }
                                        onClick={() => changePage(-1)}
                                        aria-label="Previous page"
                                    >
                                        <ChevronLeft size={18} aria-hidden="true" />
                                        Previous
                                    </button>

                                    <span className="student-request-page-number">

                                        Page {pagination.page}
                                        {" "}of {pagination.pages}

                                    </span>

                                    <button
                                        type="button"
                                        className="student-request-page-button"
                                        disabled={
                                            isLoading ||
                                            !pagination.has_next
                                        }
                                        onClick={() => changePage(1)}
                                        aria-label="Next page"
                                    >
                                        Next
                                        <ChevronRight size={18} aria-hidden="true" />
                                    </button>

                                </nav>

                            </div>

                        </section>

                    )}

                <Link
                    to="/student-dashboard"
                    className="student-request-back"
                >
                    <ArrowLeft size={19} />
                    Back to Dashboard
                </Link>

            </main>

        </div>

    );
}
