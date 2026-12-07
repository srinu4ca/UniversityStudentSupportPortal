"""Isolated middleware tests, without SQL Server or real credentials."""
import time
import pytest
from flask import Flask, jsonify, session
from security.hardening import install_security, start_authenticated_session

ORIGIN = 'http://localhost:5173'

@pytest.fixture
def client():
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY='synthetic-only',
                      STUDENT_FRONTEND_ORIGIN=ORIGIN, MAX_CONTENT_LENGTH=65536)
    install_security(app)
    @app.post('/api/mutate')
    def mutate():
        return jsonify(ok=True)
    @app.get('/api/read')
    def read():
        return jsonify(ok=True)
    return app.test_client()


def token(client):
    return client.get('/api/auth/csrf', headers={'Origin': ORIGIN}).json['csrf_token']


def test_csrf_and_origin(client):
    value = token(client)
    assert client.post('/api/mutate', headers={'Origin': ORIGIN}).status_code == 403
    assert client.post('/api/mutate', headers={'Origin': 'https://invalid.example', 'X-CSRF-Token': value}).status_code == 403
    assert client.post('/api/mutate', headers={'Origin': ORIGIN, 'X-CSRF-Token': 'wrong'}).status_code == 403
    assert client.post('/api/mutate', headers={'Origin': ORIGIN, 'X-CSRF-Token': value}).status_code == 200
    assert client.get('/api/auth/csrf').status_code == 403


@pytest.mark.parametrize('age,idle', [(28800, 0), (1800, 1800)])
def test_session_expiry(client, age, idle):
    now = int(time.time())
    with client.session_transaction() as state:
        state.update(user_id=1, authenticated_at=now-age, last_activity=now-idle)
    assert client.get('/api/read').status_code == 401
    with client.session_transaction() as state:
        assert 'user_id' not in state


def test_headers_and_size(client):
    response = client.get('/api/read')
    assert response.headers['Cache-Control'] == 'no-store'
    assert response.headers['X-Frame-Options'] == 'DENY'
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert client.post('/api/mutate', data=b'x'*65537).status_code == 413


def test_authentication_rotates_pending_state(client):
    with client.application.test_request_context():
        session['csrf_token'] = 'old'
        session['pending_login_user_id'] = 1
        start_authenticated_session(1)
        assert 'csrf_token' not in session
        assert 'pending_login_user_id' not in session
        assert session['authenticated_at'] == session['last_activity']
