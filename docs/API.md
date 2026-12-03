# Stage 1 API (prefix /api)
| Method and path | Purpose |
|---|---|
| POST /auth/register, /auth/login, /auth/logout | Accounts |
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
