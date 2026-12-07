"""Central browser API protections; no database or secret logging."""
import secrets
import time
from hmac import compare_digest
from flask import jsonify, request, session


def start_authenticated_session(user_id):
    session.clear()
    session['user_id'] = user_id
    session['authenticated_at'] = session['last_activity'] = int(time.time())
    session.permanent = True


def install_security(app):
    @app.before_request
    def protect_api():
        if not request.path.startswith('/api/') or request.method == 'OPTIONS':
            return None
        if request.content_length is not None and request.content_length > app.config.get('MAX_CONTENT_LENGTH', 65536):
            return jsonify(message='Request is too large.'), 413
        if 'user_id' in session:
            now = int(time.time())
            started = session.get('authenticated_at')
            last = session.get('last_activity')
            if (type(started) is not int or type(last) is not int
                    or not started <= last <= now
                    or now - started >= 28800 or now - last >= 1800):
                session.clear()
                return jsonify(message='Session expired. Please sign in again.'), 401
            session['last_activity'] = now
        if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
            if request.headers.get('Origin') != app.config['STUDENT_FRONTEND_ORIGIN']:
                return jsonify(message='Request origin is not permitted.'), 403
            expected = session.get('csrf_token')
            supplied = request.headers.get('X-CSRF-Token', '')
            if (not isinstance(expected, str) or not supplied.isascii()
                    or not compare_digest(expected, supplied)):
                return jsonify(message='Invalid security token. Please try again.'), 403
        return None

    @app.get('/api/auth/csrf')
    def csrf_token():
        origin = request.headers.get('Origin')
        trusted = app.config['STUDENT_FRONTEND_ORIGIN']
        if origin != trusted and not (origin is None and request.headers.get('Sec-Fetch-Site') == 'same-origin' and request.host_url.rstrip('/') == trusted):
            return jsonify(message='Request origin is not permitted.'), 403
        if not session.get('csrf_token'):
            session['csrf_token'] = secrets.token_urlsafe(32)
        return jsonify(csrf_token=session['csrf_token'])

    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        response.headers['Content-Security-Policy'] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        response.headers['Cache-Control'] = 'no-store'
        if app.config.get('SESSION_COOKIE_SECURE') and request.is_secure:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response

    @app.errorhandler(413)
    def too_large(error):
        return jsonify(message='Request is too large.'), 413

    @app.errorhandler(500)
    def internal_error(error):
        return jsonify(message='Server operation failed.'), 500
