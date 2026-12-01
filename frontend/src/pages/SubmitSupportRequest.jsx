
/**
 * Student support request submission page.
 *
 * Loads active support categories and submits validated
 * request information through the reusable Student API.
 */

import { useEffect, useRef, useState } from "react";

import {
    Link,
    useNavigate,
    useSearchParams,
} from "react-router-dom";

import {
    ArrowLeft,
    GraduationCap,
    ShieldCheck,
    Send,
    CheckCircle2,
    AlertCircle,
} from "lucide-react";

import {
    getSession,
    getSupportCategories,
    createSupportRequest,
} from "../services/studentApi";

import "./StudentRequests.css";


const MAX_SUBJECT_LENGTH = 200;
const MAX_DESCRIPTION_LENGTH = 5000;


export default function SubmitSupportRequest() {

    const navigate = useNavigate();
    const [searchParams] = useSearchParams();

    const preselectedCategory =
        searchParams.get("category");

    const [categories, setCategories] = useState([]);

    const [categoryId, setCategoryId] = useState("");
    const [subject, setSubject] = useState("");
    const [description, setDescription] = useState("");

    const [isLoading, setIsLoading] = useState(true);
    const [isSubmitting, setIsSubmitting] = useState(false);

    const [loadError, setLoadError] = useState("");
    const [submitError, setSubmitError] = useState("");

    const [fieldErrors, setFieldErrors] = useState({});
    const [submittedRequest, setSubmittedRequest] = useState(null);

    const [reloadKey, setReloadKey] = useState(0);

    const submissionLock = useRef(false);
    const mounted = useRef(false);


    useEffect(() => {
        mounted.current = true;

        return () => {
            mounted.current = false;
        };
    }, []);


    /**
     * Verify the student session and retrieve active categories.
     */
    useEffect(() => {

        const controller = new AbortController();

        async function loadPage() {

            setIsLoading(true);
            setLoadError("");

            try {

                await getSession(controller.signal);

                const availableCategories =
                    await getSupportCategories(
                        controller.signal
                    );

                if (controller.signal.aborted) {
                    return;
                }

                setCategories(availableCategories);

                const selectedCategory =
                    availableCategories.find(
                        (category) =>
                            String(category.id) ===
                            preselectedCategory
                    );

                if (selectedCategory) {
                    setCategoryId(
                        String(selectedCategory.id)
                    );
                } else {
                    setCategoryId("");
                }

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
                    "Unable to load support categories."
                );

            } finally {

                if (!controller.signal.aborted) {
                    setIsLoading(false);
                }
            }
        }

        loadPage();

        return () => controller.abort();

    }, [
        navigate,
        preselectedCategory,
        reloadKey,
    ]);


    /**
     * Validate student-controlled fields before submission.
     * Flask independently validates the same information.
     */
    function validateForm() {

        const errors = {};

        const selectedCategory = categories.find(
            (category) =>
                String(category.id) === categoryId
        );

        if (!selectedCategory) {
            errors.categoryId =
                "Please select a valid support category.";
        }

        if (!subject.trim()) {

            errors.subject =
                "Please enter a subject.";

        } else if (
            subject.trim().length > MAX_SUBJECT_LENGTH
        ) {

            errors.subject =
                `Subject cannot exceed ${MAX_SUBJECT_LENGTH} characters.`;
        }

        if (!description.trim()) {

            errors.description =
                "Please describe the support you require.";

        } else if (
            description.trim().length >
            MAX_DESCRIPTION_LENGTH
        ) {

            errors.description =
                `Description cannot exceed ${MAX_DESCRIPTION_LENGTH} characters.`;
        }

        setFieldErrors(errors);

        return Object.keys(errors).length === 0;
    }


    /**
     * Remove an individual validation error when editing.
     */
    function clearFieldError(field) {

        setFieldErrors((previous) => ({
            ...previous,
            [field]: "",
        }));
    }


    /**
     * Submit a new support request.
     */
    async function handleSubmit(event) {

        event.preventDefault();

        if (
            submissionLock.current ||
            isLoading ||
            loadError ||
            submittedRequest
        ) {
            return;
        }

        setSubmitError("");

        if (!validateForm()) {
            return;
        }

        submissionLock.current = true;
        setIsSubmitting(true);

        try {

            const result = await createSupportRequest({
                categoryId: Number(categoryId),
                subject: subject.trim(),
                description: description.trim(),
            });

            if (!mounted.current) {
                return;
            }

            setSubmittedRequest(result);

            // Clear sensitive form information after success.
            setCategoryId("");
            setSubject("");
            setDescription("");
            setFieldErrors({});

        } catch (error) {

            if (!mounted.current) {
                return;
            }

            if (error.status === 401) {

                navigate("/", { replace: true });
                return;
            }

            if (
                !error.status ||
                error.status >= 500 ||
                (
                    error.status >= 200 &&
                    error.status < 300
                )
            ) {

                setSubmitError(
                    "Submission could not be confirmed. " +
                    "Please check My Requests before retrying."
                );

            } else {

                setSubmitError(
                    error.message ||
                    "Unable to submit your support request."
                );
            }

        } finally {

            submissionLock.current = false;

            if (mounted.current) {
                setIsSubmitting(false);
            }
        }
    }


    /**
     * Prevent accidental loss of an unfinished request
     * when using the page's navigation controls.
     */
    function handleCancel(event) {

        if (submissionLock.current) {

            event.preventDefault();
            return;
        }

        const hasUnsavedInformation =
            subject.trim() || description.trim();

        if (
            hasUnsavedInformation &&
            !window.confirm(
                "Leave this page? Your unsaved request will be lost."
            )
        ) {
            event.preventDefault();
        }
    }


    return (

        <div className="student-request-page">

            <header className="student-request-header">

                <GraduationCap size={34} />

                <span>
                    University Student Support Portal
                </span>

            </header>

            <main className="student-request-container">

                <Link
                    to="/student-dashboard"
                    className="student-request-back"
                    onClick={handleCancel}
                >
                    <ArrowLeft size={19} />
                    Back to Dashboard
                </Link>

                <div className="student-request-heading">

                    <h1>Submit a Support Request</h1>

                    <p>
                        Tell us how we can support you.
                        Our university support team will
                        review your request.
                    </p>

                </div>

                {isLoading && (

                    <section
                        className="student-request-card"
                        role="status"
                    >
                        Loading support categories...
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
                                setReloadKey((value) => value + 1)
                            }
                        >
                            Try Again
                        </button>

                    </section>

                )}

                {submittedRequest && (

                    <section
                        className="student-request-card
                                   student-request-success"
                        role="status"
                    >

                        <CheckCircle2 size={58} />

                        <h2>
                            Request Submitted Successfully
                        </h2>

                        <p>
                            Your support request has been
                            received.
                        </p>

                        <div className="student-request-reference">

                            <span>Your Request Reference</span>

                            <strong>
                                {submittedRequest.request_reference}
                            </strong>

                        </div>


                        <div className="student-request-actions">

                            <Link
                                to="/student-dashboard"
                                className="student-request-secondary"
                            >
                                Back to Dashboard
                            </Link>

                            <Link
                                to="/student/requests"
                                className="student-request-primary"
                            >
                                View My Requests
                            </Link>

                        </div>

                    </section>

                )}

                {!isLoading &&
                    !loadError &&
                    !submittedRequest && (

                        <form
                            className="student-request-card"
                            onSubmit={handleSubmit}
                            noValidate
                        >

                            <div className="student-request-field">

                                <label htmlFor="support-category">
                                    Support Category *
                                </label>

                                <select
                                    id="support-category"
                                    value={categoryId}
                                    required
                                    disabled={
                                        isSubmitting ||
                                        categories.length === 0
                                    }
                                    aria-invalid={
                                        Boolean(fieldErrors.categoryId)
                                    }
                                    aria-describedby="category-error"
                                    onChange={(event) => {
                                        setCategoryId(event.target.value);
                                        clearFieldError("categoryId");
                                    }}
                                >

                                    <option value="">
                                        Select a support category
                                    </option>

                                    {categories.map((category) => (

                                        <option
                                            key={category.id}
                                            value={category.id}
                                        >
                                            {category.name}
                                        </option>

                                    ))}

                                </select>

                                <span
                                    id="category-error"
                                    className="student-request-field-error"
                                >
                                    {fieldErrors.categoryId}
                                </span>

                                {categories.length === 0 && (
                                    <p role="status">
                                        No support categories are
                                        currently available.
                                    </p>
                                )}

                            </div>

                            <div className="student-request-field">

                                <label htmlFor="request-subject">
                                    Subject *
                                </label>

                                <input
                                    id="request-subject"
                                    type="text"
                                    placeholder="Enter a brief subject for your request"
                                    value={subject}
                                    maxLength={MAX_SUBJECT_LENGTH}
                                    disabled={isSubmitting}
                                    required
                                    aria-invalid={
                                        Boolean(fieldErrors.subject)
                                    }
                                    aria-describedby="subject-count subject-error"
                                    onChange={(event) => {
                                        setSubject(event.target.value);
                                        clearFieldError("subject");
                                    }}
                                />

                                <div
                                    id="subject-count"
                                    className="student-request-counter"
                                >
                                    {subject.length} / {MAX_SUBJECT_LENGTH}
                                </div>

                                <span
                                    id="subject-error"
                                    className="student-request-field-error"
                                >
                                    {fieldErrors.subject}
                                </span>

                            </div>

                            <div className="student-request-field">

                                <label htmlFor="request-description">
                                    Description *
                                </label>

                                <textarea
                                    id="request-description"
                                    placeholder="Please describe the support you require..."
                                    value={description}
                                    maxLength={MAX_DESCRIPTION_LENGTH}
                                    disabled={isSubmitting}
                                    required
                                    rows={7}
                                    aria-invalid={
                                        Boolean(fieldErrors.description)
                                    }
                                    aria-describedby="description-count description-error"
                                    onChange={(event) => {
                                        setDescription(event.target.value);
                                        clearFieldError("description");
                                    }}
                                />

                                <div
                                    id="description-count"
                                    className="student-request-counter"
                                >
                                    {description.length} / {MAX_DESCRIPTION_LENGTH}
                                </div>

                                <span
                                    id="description-error"
                                    className="student-request-field-error"
                                >
                                    {fieldErrors.description}
                                </span>

                            </div>

                            <div className="student-request-privacy">

                                <ShieldCheck size={26} />

                                <div>

                                    <strong>Your privacy matters</strong>

                                    <p>
                                        Only provide information necessary
                                        to process your request. Do not
                                        include passwords or payment card
                                        details.
                                    </p>

                                </div>

                            </div>

                            {submitError && (

                                <div
                                    className="student-request-alert"
                                    role="alert"
                                >

                                    <AlertCircle size={20} />

                                    <span>{submitError}</span>

                                </div>

                            )}

                            <div className="student-request-actions">

                                <Link
                                    to="/student-dashboard"
                                    className="student-request-secondary"
                                    onClick={handleCancel}
                                    aria-disabled={isSubmitting}
                                >
                                    Cancel
                                </Link>

                                <button
                                    type="submit"
                                    className="student-request-primary"
                                    disabled={
                                        isSubmitting ||
                                        categories.length === 0
                                    }
                                >

                                    <Send size={18} />

                                    {isSubmitting
                                        ? "Submitting..."
                                        : "Submit Request"}

                                </button>

                            </div>

                        </form>

                    )}

            </main>

        </div>
    );
}
