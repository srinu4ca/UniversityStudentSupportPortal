
/**
 * Student support request details page.
 *
 * Displays an individual support request belonging
 * to the authenticated student.
 *
 * Flask independently enforces authentication,
 * role-based authorisation and record ownership.
 */

import { useEffect, useState } from "react";

import {
    Link,
    useNavigate,
    useParams,
} from "react-router-dom";

import {
    ArrowLeft,
    GraduationCap,
    Users,
    ShieldCheck,
    AlertCircle,
} from "lucide-react";

import {
    getSession,
    getSupportRequestDetails,
} from "../services/studentApi";

import "./StudentRequests.css";

const requestStatusLabel = (status) => status === "New" ? "Open" : status;


const REQUEST_ID_PATTERN = /^SR-[A-F0-9]{32}$/;

const STATUS_CLASSES = Object.freeze({
    "New": "new",
    "In Progress": "in-progress",
    "Awaiting Student": "awaiting-student",
    "Closed": "closed",
});


/**
 * Format a server-provided timestamp using
 * the browser's local timezone.
 */
function formatDateTime(value) {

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
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
    }).format(date);
}


/**
 * Map recognised statuses to presentation classes.
 */
function getStatusClass(status) {

    return Object.hasOwn(STATUS_CLASSES, status)
        ? STATUS_CLASSES[status]
        : "unknown";
}


export default function RequestDetails() {

    const navigate = useNavigate();

    const { reference } = useParams();

    const [requestDetails, setRequestDetails] =
        useState(null);

    const [isLoading, setIsLoading] = useState(true);

    const [loadError, setLoadError] = useState("");

    const [isNotFound, setIsNotFound] = useState(false);

    const [reloadKey, setReloadKey] = useState(0);


    /**
     * Verify the student session and retrieve the
     * requested support case.
     */
    useEffect(() => {

        const controller = new AbortController();

        async function loadRequestDetails() {

            setIsLoading(true);
            setLoadError("");
            setIsNotFound(false);
            setRequestDetails(null);

            try {

                await getSession(controller.signal);

                if (controller.signal.aborted) {
                    return;
                }

                // Client-side format validation.
                // Flask independently validates the reference.
                if (
                    typeof reference !== "string" ||
                    !REQUEST_ID_PATTERN.test(reference)
                ) {

                    setIsNotFound(true);

                    setLoadError(
                        "The requested support request could not be found."
                    );

                    return;
                }

                const result =
                    await getSupportRequestDetails(
                        reference,
                        controller.signal
                    );

                if (controller.signal.aborted) {
                    return;
                }

                // Validate the expected response fields.
                if (
                    !result ||
                    result.request_reference !== reference ||
                    typeof result.category !== "string" ||
                    typeof result.subject !== "string" ||
                    typeof result.description !== "string" ||
                    !Object.hasOwn(
                        STATUS_CLASSES,
                        result.status
                    ) ||
                    typeof result.created_at !== "string" ||
                    typeof result.updated_at !== "string" ||
                    (
                        result.closed_at !== null &&
                        typeof result.closed_at !== "string"
                    ) ||
                    result.is_archived !== false ||
                    (
                        result.assigned_staff !== null &&
                        (
                            !result.assigned_staff ||
                            typeof result.assigned_staff.name
                            !== "string" ||
                            (
                                result.assigned_staff.department
                                !== null &&
                                typeof result.assigned_staff.department
                                !== "string"
                            )
                        )
                    )
                ) {
                    throw new Error(
                        "Unable to read the support request details."
                    );
                }

                setRequestDetails(result);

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

                if (error.status === 404) {

                    setIsNotFound(true);

                    setLoadError(
                        "The requested support request could not be found."
                    );

                    return;
                }

                setLoadError(
                    error.message ||
                    "Unable to load the support request details."
                );

            } finally {

                if (!controller.signal.aborted) {
                    setIsLoading(false);
                }
            }
        }

        loadRequestDetails();

        return () => controller.abort();

    }, [navigate, reference, reloadKey]);


    return (

        <div className="student-request-page">

            <header className="student-request-header">

                <GraduationCap size={34} />

                <span>
                    University Student Support
                </span>

            </header>


            <main className="student-request-container
                             student-request-details-container">

                <Link
                    to="/student/requests"
                    className="student-request-back"
                >
                    <ArrowLeft size={19} />
                    Back to My Requests
                </Link>


                <div className="student-request-heading">

                    <h1>Request Details</h1>

                    <p>
                        View the information and current
                        progress of your support request.
                    </p>

                </div>


                {isLoading && (

                    <section
                        className="student-request-card"
                        role="status"
                    >
                        Loading support request details...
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

                        <div className="student-request-actions">

                            <Link
                                to="/student/requests"
                                className="student-request-secondary"
                            >
                                Back to My Requests
                            </Link>

                            {!isNotFound && (

                                <button
                                    type="button"
                                    className="student-request-primary"
                                    onClick={() =>
                                        setReloadKey(
                                            (previous) =>
                                                previous + 1
                                        )
                                    }
                                >
                                    Try Again
                                </button>

                            )}

                        </div>

                    </section>

                )}


                {!isLoading &&
                    !loadError &&
                    requestDetails &&
                    requestDetails.request_reference === reference && (

                        <>

                            <section
                                className="student-request-card
                                       student-request-details-card"
                                aria-label="Support request information"
                            >

                                <div className="student-request-details-header">

                                    <div className="student-request-details-reference">

                                        <span>Request ID</span>

                                        <strong>
                                            {requestDetails.request_reference}
                                        </strong>

                                    </div>

                                    <span
                                        className={
                                            "student-request-status " +
                                            getStatusClass(
                                                requestDetails.status
                                            )
                                        }
                                    >
                                        {requestStatusLabel(requestDetails.status)}
                                    </span>

                                </div>


                                <dl className="student-request-details-grid">

                                    <div className="student-request-detail-item">

                                        <dt>Support Category</dt>

                                        <dd>
                                            {requestDetails.category}
                                        </dd>

                                    </div>


                                    <div className="student-request-detail-item">

                                        <dt>Current Status</dt>

                                        <dd>
                                            {requestStatusLabel(requestDetails.status)}
                                        </dd>

                                    </div>


                                    <div className="student-request-detail-item">

                                        <dt>Submitted</dt>

                                        <dd>
                                            {formatDateTime(
                                                requestDetails.created_at
                                            )}
                                        </dd>

                                    </div>


                                    <div className="student-request-detail-item">

                                        <dt>Last Updated</dt>

                                        <dd>
                                            {formatDateTime(
                                                requestDetails.updated_at
                                            )}
                                        </dd>

                                    </div>


                                    {requestDetails.closed_at && (

                                        <div className="student-request-detail-item">

                                            <dt>Closed</dt>

                                            <dd>
                                                {formatDateTime(
                                                    requestDetails.closed_at
                                                )}
                                            </dd>

                                        </div>

                                    )}

                                </dl>


                                <div className="student-request-detail-section">

                                    <h2>Subject</h2>

                                    <p className="student-request-detail-subject">
                                        {requestDetails.subject}
                                    </p>

                                </div>


                                <div className="student-request-detail-section">

                                    <h2>Description</h2>

                                    <div
                                        className="student-request-detail-description"
                                        style={{
                                            whiteSpace: "pre-wrap",
                                            overflowWrap: "anywhere",
                                        }}
                                    >
                                        {requestDetails.description}
                                    </div>

                                </div>

                            </section>


                            <section
                                className="student-request-card
                                       student-request-staff-card"
                                aria-label="Assigned support staff"
                            >

                                <div className="student-request-section-heading">

                                    <Users size={24} />

                                    <h2>Assigned Support Staff</h2>

                                </div>


                                {requestDetails.assigned_staff ? (

                                    <dl className="student-request-details-grid">

                                        <div className="student-request-detail-item">

                                            <dt>Staff Member</dt>

                                            <dd>
                                                {
                                                    requestDetails
                                                        .assigned_staff.name
                                                }
                                            </dd>

                                        </div>

                                        <div className="student-request-detail-item">

                                            <dt>Department</dt>

                                            <dd>
                                                {
                                                    requestDetails
                                                        .assigned_staff.department ||
                                                    "Not specified"
                                                }
                                            </dd>

                                        </div>

                                    </dl>

                                ) : (

                                    <div className="student-request-unassigned">

                                        <strong>Not yet assigned</strong>

                                        <p>
                                            No support staff member is
                                            currently assigned to this request.
                                        </p>

                                    </div>

                                )}

                            </section>


                            <div className="student-request-privacy">

                                <ShieldCheck size={26} />

                                <div>

                                    <strong>Your privacy matters</strong>

                                    <p>
                                        Your request information is accessible
                                        only to authorised users.
                                    </p>

                                </div>

                            </div>


                            <div className="student-request-actions">

                                <Link
                                    to="/student/requests"
                                    className="student-request-primary"
                                >
                                    Back to My Requests
                                </Link>

                            </div>

                        </>

                    )}

            </main>

        </div>

    );
}
