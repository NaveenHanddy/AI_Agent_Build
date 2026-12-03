# Stage 1 API (prefix /api)
| Method and path | Purpose |
|---|---|
| GET /auth/csrf | Set the CSRF cookie |
| POST /auth/register, /auth/login, /auth/logout | Accounts |
| GET /auth/me | Current user |
| GET, POST /projects | List, create |
| GET, PATCH /projects/{id} | View, edit, archive |
| POST /projects/{id}/requirements | Submit raw text |
| POST /projects/{id}/analyses | Start analysis, returns run id |
| GET /analyses/{id} | Status and errors |
| POST /analyses/{id}/cancel | Cancel |
| GET /projects/{id}/versions | Version list |
| GET, PATCH /versions/{id} | Read, edit a draft |
| POST /versions/{id}/approve | Approve |
| GET /versions/{id}/srs | SRS markdown |
| GET /projects/{id}/usage | Token usage and run history |

Errors: {"error": {"code": "...", "message": "..."}}. Return 404 for projects the user cannot access.

## Authentication
Django session cookie plus CSRF. Every endpoint requires a login unless noted (`/health`, `/auth/csrf`, `/auth/register`, `/auth/login` do not).

1. `GET /auth/csrf` returns 204 and sets the `csrftoken` cookie.
2. Send its value in the `X-CSRFToken` header on every POST, PATCH and DELETE, including register and login.
3. Login and register issue a new session and a new CSRF token: read the cookie again afterwards.

| Endpoint | Body | Success | Errors |
|---|---|---|---|
| POST /auth/register | `{username, email, password}` | 201 user, logged in | 403 forbidden (CSRF), 409 conflict, 422 validation_error |
| POST /auth/login | `{login, password}`; `login` is username or email, case-insensitive | 200 user | 401 invalid_credentials, 403 forbidden |
| POST /auth/logout | none | 204 | 401 unauthorized, 403 forbidden |
| GET /auth/me | none | 200 user | 401 unauthorized |

User: `{"id": 1, "username": "alice", "email": "alice@example.com"}`. Usernames cannot contain `@`; usernames and emails are unique ignoring case; emails are stored lower-case. Passwords must pass Django's password validators.
