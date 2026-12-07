import { secureFetch } from "../services/secureApi.js";

import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
    GraduationCap,
    UserRound,
    Mail,
    IdCard,
    LockKeyhole,
    Eye,
    EyeOff,
    ArrowLeft,
    CircleHelp,
} from "lucide-react";
import "./Signup.css";

const initialForm = {
    studentId: "",
    firstName: "",
    middleName: "",
    lastName: "",
    email: "",
    password: "",
    confirmPassword: "",
};

const universityEmailPattern =
    /^[a-zA-Z0-9._%+-]+@gmail\.com$/i;

function Signup() {
    const navigate = useNavigate();
    const [form, setForm] = useState(initialForm);
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [serverError, setServerError] = useState("");
    const [errors, setErrors] = useState({});
    const [showPassword, setShowPassword] = useState(false);
    const [showConfirm, setShowConfirm] = useState(false);

    function handleChange(event) {
        const { name, value } = event.target;

        setForm((previous) => ({
            ...previous,
            [name]: value,
        }));

        setErrors((previous) => ({
            ...previous,
            [name]: "",
        }));
    }

    function validateForm() {
        const nextErrors = {};

        if (!form.studentId.trim()) {
            nextErrors.studentId = "Student ID is required.";
        }

        if (!form.firstName.trim()) {
            nextErrors.firstName = "First name is required.";
        }

        if (!form.lastName.trim()) {
            nextErrors.lastName = "Last name is required.";
        }

        if (!form.email.trim()) {
            nextErrors.email = "Email address is required.";
        } else if (!universityEmailPattern.test(form.email.trim())) {
            nextErrors.email =
                "Please enter a valid Gmail address ending with @gmail.com.";
        }


        const password = form.password;

        if (password.length < 12) {
            nextErrors.password =
                "Password must contain at least 12 characters.";
        } else if (!/[A-Z]/.test(password)) {
            nextErrors.password =
                "Password must contain at least one uppercase letter.";
        } else if (!/[0-9]/.test(password)) {
            nextErrors.password =
                "Password must contain at least one number.";
        } else if (!/[^A-Za-z0-9]/.test(password)) {
            nextErrors.password =
                "Password must contain at least one special character.";
        }

        if (form.password !== form.confirmPassword) {
            nextErrors.confirmPassword =
                "Passwords do not match.";
        }

        if (!form.confirmPassword) {
            nextErrors.confirmPassword =
                "Please confirm your password.";
        }

        return nextErrors;
    }


    async function handleSubmit(event) {
        event.preventDefault();

        if (isSubmitting) {
            return;
        }

        setServerError("");

        // Step 1: Validate the registration form
        const validationErrors = validateForm();
        setErrors(validationErrors);

        if (Object.keys(validationErrors).length > 0) {
            return;
        }

        // Step 2: Start registration
        setIsSubmitting(true);

        try {
            // Step 3: Send student details to Flask
            const response = await secureFetch(
                "http://127.0.0.1:5000/api/auth/register",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    body: JSON.stringify({
                        student_id: form.studentId.trim(),
                        first_name: form.firstName.trim(),
                        middle_name: form.middleName.trim(),
                        last_name: form.lastName.trim(),
                        email: form.email.trim().toLowerCase(),
                        password: form.password,
                    }),
                }
            );

            const result = await response.json().catch(() => null);

            // Step 4: Handle registration errors
            if (response.status === 429) {
                setServerError(
                    result?.message ||
                    "Too many registration requests. Please wait before trying again."
                );
                return;
            }

            if (!response.ok) {
                setServerError(
                    result?.message ||
                    "Registration failed. Please try again."
                );
                return;
            }

            if (!result || typeof result !== "object" || Array.isArray(result)) {
                setServerError(
                    "Unexpected server response. Please try again later."
                );
                return;
            }

            // Step 5: Open OTP page only after success
            navigate("/otp-verification", {
                state: {
                    email: form.email.trim().toLowerCase(),
                },
            });

        } catch (error) {
            console.error("Registration request failed:", error);

            setServerError(
                "Unable to connect to the server. Please check that Flask is running."
            );

        } finally {
            setIsSubmitting(false);
        }
    }


    function renderInput({
        label,
        name,
        icon: Icon,
        type = "text",
        placeholder,
        required = false,
        autoComplete,
    }) {
        return (
            <div className="signup-field">
                <label htmlFor={name}>
                    {label} {required && <span>*</span>}
                </label>

                <div className="signup-input">
                    <Icon size={18} />
                    <input
                        id={name}
                        name={name}
                        type={type}
                        value={form[name]}
                        onChange={handleChange}
                        placeholder={placeholder}
                        autoComplete={autoComplete}
                        aria-invalid={Boolean(errors[name])}
                        aria-describedby={
                            errors[name] ? `${name}-error` : undefined
                        }
                        required={required}
                    />
                </div>

                {errors[name] && (
                    <small
                        id={`${name}-error`}
                        className="signup-error"
                        role="alert"
                    >
                        {errors[name]}
                    </small>
                )}
            </div>
        );
    }

    return (
        <main className="signup-layout">
            <section className="signup-left">
                <div className="signup-container">
                    <div className="signup-brand">
                        <GraduationCap size={32} />
                        <span>University Student Support Portal</span>
                    </div>

                    <Link to="/" className="signup-back">
                        <ArrowLeft size={17} />
                        Back to Login
                    </Link>

                    <h1>Create Student Account</h1>
                    <p className="signup-subtitle">
                        Register to access university support services.
                    </p>

                    <form onSubmit={handleSubmit} noValidate>
                        {renderInput({
                            label: "Student ID",
                            name: "studentId",
                            icon: IdCard,
                            placeholder: "Enter your Student ID",
                            required: true,
                            autoComplete: "off",
                        })}

                        <div className="signup-grid">
                            {renderInput({
                                label: "First Name",
                                name: "firstName",
                                icon: UserRound,
                                placeholder: "First name",
                                required: true,
                                autoComplete: "given-name",
                            })}

                            {renderInput({
                                label: "Middle Name",
                                name: "middleName",
                                icon: UserRound,
                                placeholder: "Middle name (optional)",
                                autoComplete: "additional-name",
                            })}
                        </div>

                        {renderInput({
                            label: "Last Name",
                            name: "lastName",
                            icon: UserRound,
                            placeholder: "Last name",
                            required: true,
                            autoComplete: "family-name",
                        })}

                        {renderInput({
                            label: "Email Address",
                            name: "email",
                            icon: Mail,
                            type: "email",
                            placeholder: "student@gmail.com",
                            required: true,
                            autoComplete: "email",
                        })}

                        <p className="signup-hint">
                            Only Gmail addresses (@gmail.com) are accepted.
                        </p>

                        <div className="signup-field">
                            <label htmlFor="password">
                                Password <span>*</span>
                            </label>

                            <div className="signup-input">
                                <LockKeyhole size={18} />
                                <input
                                    id="password"
                                    name="password"
                                    type={showPassword ? "text" : "password"}
                                    placeholder="Create a password"
                                    value={form.password}
                                    onChange={handleChange}
                                    autoComplete="new-password"
                                    aria-invalid={Boolean(errors.password)}
                                    required
                                />
                                <button
                                    type="button"
                                    className="signup-eye"
                                    aria-label={
                                        showPassword ? "Hide password" : "Show password"
                                    }
                                    onClick={() => setShowPassword(!showPassword)}
                                >
                                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                                </button>

                            </div>
                            <p className="signup-hint">
                                {/*Password must contain at least 12 characters,
                                one uppercase letter, one number and one special character.*/}
                            </p>
                            {errors.password && (
                                <small className="signup-error" role="alert">
                                    {errors.password}
                                </small>
                            )}
                        </div>
                        <p className="password-hint">
                            Password must contain at least 12 characters,
                            one uppercase letter, one number and one special character.
                        </p>

                        <div className="signup-field">
                            <label htmlFor="confirmPassword">
                                Confirm Password <span>*</span>
                            </label>

                            <div className="signup-input">
                                <LockKeyhole size={18} />
                                <input
                                    id="confirmPassword"
                                    name="confirmPassword"
                                    type={showConfirm ? "text" : "password"}
                                    placeholder="Confirm your password"
                                    value={form.confirmPassword}
                                    onChange={handleChange}
                                    autoComplete="new-password"
                                    aria-invalid={Boolean(errors.confirmPassword)}
                                    required
                                />
                                <button
                                    type="button"
                                    className="signup-eye"
                                    aria-label={
                                        showConfirm ? "Hide password" : "Show password"
                                    }
                                    onClick={() => setShowConfirm(!showConfirm)}
                                >
                                    {showConfirm ? <EyeOff size={18} /> : <Eye size={18} />}
                                </button>
                            </div>

                            {errors.confirmPassword && (
                                <small className="signup-error" role="alert">
                                    {errors.confirmPassword}
                                </small>
                            )}
                        </div>


                        {serverError && (
                            <p
                                className="signup-error"
                                role="alert"
                                style={{ marginBottom: "12px" }}
                            >
                                {serverError}
                            </p>
                        )}

                        <button
                            className="signup-submit"
                            type="submit"
                            disabled={isSubmitting}
                        >
                            {isSubmitting ? "Creating Account..." : "Sign Up"}
                        </button>

                    </form>

                    <p className="signup-login">
                        Already have an account? <Link to="/">Login</Link>
                    </p>
                </div>
            </section>

            <section className="signup-right">
                <div className="signup-welcome">
                    <CircleHelp size={54} strokeWidth={1.5} />

                    <h2>Start Your University Support Journey</h2>

                    <p>
                        Create your student account to access academic,
                        financial, wellbeing, disability, accommodation
                        and general support services.
                    </p>

                    <div className="signup-art" aria-hidden="true">
                        <GraduationCap size={105} strokeWidth={1.3} />
                        <CircleHelp size={75} strokeWidth={1.3} />
                    </div>

                    <p>
                        Your support, all in one place.
                    </p>
                </div>
            </section>
        </main>
    );
}

export default Signup;
