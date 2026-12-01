
/**
 * Student API service.
 *
 * Centralises communication between the React frontend
 * and the authenticated Flask Student API.
 */

const API_BASE_URL = (
    import.meta.env.VITE_API_BASE_URL ||
    "http://localhost:5000/api"
).replace(/\/+$/, "");


/**
 * Represents an API or network communication error.
 */
export class ApiError extends Error {
    constructor(message, status = 0) {
        super(message);

        this.name = "ApiError";
        this.status = status;
    }
}


/**
 * Determine whether authentication or authorisation failed.
 */
export function isAuthenticationError(error) {
    return (
        error instanceof ApiError &&
        (error.status === 401 || error.status === 403)
    );
}


/**
 * Execute an API request with consistent credentials,
 * response validation and error handling.
 */
async function apiRequest(
    endpoint,
    {
        method = "GET",
        body,
        signal,
    } = {}
) {
    const headers = {
        Accept: "application/json",
    };

    const options = {
        method,
        headers,
        credentials: "include",
        cache: "no-store",
        signal,
    };

    if (body !== undefined) {
        headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
    }

    let response;

    try {
        response = await fetch(
            `${API_BASE_URL}${endpoint}`,
            options
        );
    } catch (error) {
        if (error.name === "AbortError") {
            throw error;
        }

        throw new ApiError(
            "Unable to connect to the server. Please try again."
        );
    }

    const result = await response.json().catch(() => null);

    if (!response.ok) {
        const defaultMessages = {
            400: "Please check the information you entered.",
            401: "Your session has expired. Please log in again.",
            403: "You do not have permission to perform this action.",
            404: "The requested information could not be found.",
            413: "The submitted request is too large.",
            415: "The submitted request format is unsupported.",
            429: "Too many requests. Please wait before trying again.",
            500: "A server error occurred. Please try again later.",
        };

        const serverMessage =
            typeof result?.message === "string"
                ? result.message
                : null;

        throw new ApiError(
            response.status >= 500
                ? "A server error occurred. Please try again later."
                : serverMessage ||
                defaultMessages[response.status] ||
                "Unable to complete your request.",
            response.status
        );
    }

    if (
        !result ||
        typeof result !== "object" ||
        Array.isArray(result)
    ) {
        throw new ApiError(
            "Unexpected server response. Please try again later.",
            response.status
        );
    }

    return result;
}


/**
 * Verify the current authenticated session.
 */
export async function getSession(signal) {
    const result = await apiRequest(
        "/auth/session",
        { signal }
    );

    if (
        result.authenticated !== true ||
        result.user?.role !== "student"
    ) {
        throw new ApiError(
            "A valid student session is required.",
            403
        );
    }

    return result.user;
}


/**
 * Retrieve the authenticated student's profile.
 */
export async function getStudentProfile(signal) {
    const result = await apiRequest(
        "/student/profile",
        { signal }
    );

    if (
        result.status !== "success" ||
        !result.profile ||
        typeof result.profile !== "object" ||
        Array.isArray(result.profile)
    ) {
        throw new ApiError(
            "Unable to retrieve your student profile."
        );
    }

    return result.profile;
}


/**
 * Retrieve active university support categories.
 */
export async function getSupportCategories(signal) {
    const result = await apiRequest(
        "/student/support-categories",
        { signal }
    );

    if (
        result.status !== "success" ||
        !Array.isArray(result.categories)
    ) {
        throw new ApiError(
            "Unable to retrieve support categories."
        );
    }

    return result.categories;
}


/**
 * Submit a new support request.
 *
 * Only permitted student-controlled fields are sent.
 * Ownership and initial case status are determined by Flask.
 */
export async function createSupportRequest({
    categoryId,
    subject,
    description,
}) {
    const result = await apiRequest(
        "/student/support-requests",
        {
            method: "POST",
            body: {
                category_id: categoryId,
                subject: subject.trim(),
                description: description.trim(),
            },
        }
    );

    if (
        result.status !== "success" ||
        typeof result.request?.request_reference !== "string"
    ) {
        throw new ApiError(
            "Submission could not be confirmed. Check My Requests before retrying."
        );
    }

    return result.request;
}


/**
 * Retrieve the student's own support requests.
 */
export async function getSupportRequests({
    page = 1,
    perPage = 20,
    signal,
} = {}) {
    const parameters = new URLSearchParams({
        page: String(page),
        per_page: String(perPage),
    });

    const result = await apiRequest(
        `/student/support-requests?${parameters.toString()}`,
        { signal }
    );

    if (
        result.status !== "success" ||
        !Array.isArray(result.requests) ||
        !result.pagination ||
        typeof result.pagination !== "object"
    ) {
        throw new ApiError(
            "Unable to retrieve your support requests."
        );
    }

    return {
        requests: result.requests,
        pagination: result.pagination,
    };
}


/**
 * Retrieve an individual support request.
 */
export async function getSupportRequestDetails(
    reference,
    signal
) {
    const safeReference = encodeURIComponent(reference);

    const result = await apiRequest(
        `/student/support-requests/${safeReference}`,
        { signal }
    );

    if (
        result.status !== "success" ||
        typeof result.request?.request_reference !== "string"
    ) {
        throw new ApiError(
            "Unable to retrieve support request details."
        );
    }

    return result.request;
}


/**
 * Terminate the current authenticated session.
 */
export async function logoutStudent() {
    return apiRequest(
        "/auth/logout",
        { method: "POST" }
    );
}
