---
icon: lucide/server
---

# Production Deployment

- the database needs PostgreSQL 15 or newer with PostGIS
- pooling of DB connections from georama to its own DB has to be handled externally
  (suggestion: pg_bouncer)

Build prod image

```shell
docker build -t local/georama:prod .
```

Run prod image ([--init](https://docs.docker.com/reference/compose-file/services/#init)
replaces tini, it's now included in docker)

```shell
docker run --rm --env-file .env.prod --init docker.io/local/georama:prod
```

## Security Settings

The settings below decide who gets in and how and if at all. Their defaults are the safe
choice for a
deployment on the internet; each table shows when to deviate. All variables are listed
in [Environment Variables](environment.md).

### HTTP Basic authentication

`GEORAMA_BASIC_AUTH_ENABLED` lets clients send username and password with every request,
without a session. QGIS does this for WMS, WFS and OGC API Features when a layer is
added with a username and password.

| Situation                                                   | Setting                                                                       |
|-------------------------------------------------------------|-------------------------------------------------------------------------------|
| Everyone uses the browser or GeoGirafe                      | `false` (default)                                                             |
| QGIS users load protected layers with username and password | `true`                                                                        |
| Reachable from the internet with `true`                     | additionally a rate limit per ip address in front of Georama (ingress, proxy) |

Superusers can't use HTTP Basic, they get the same answer as for a wrong password. They
use a separate account without superuser rights in QGIS. A refused superuser is logged
as
a warning.

### Failed password logins

Every way a password reaches Georama (login page, admin login, HTTP Basic) counts failed
logins per username. Once `GEORAMA_LOGIN_ATTEMPTS_LIMIT` failures fall within
`GEORAMA_LOGIN_ATTEMPTS_BLOCKED_MINUTES`, the username is refused with HTTP 429 until
the
oldest failure is older than that, even with the right password. Successful logins don't
count.

| Situation                                           | Setting                                                    |
|-----------------------------------------------------|------------------------------------------------------------|
| Default                                             | `5` failures in `5` minutes                                |
| Users complain about being blocked by typos         | raise the limit, e.g. `10`                                 |
| Accounts with valuable rights, public internet      | lower the limit or raise the minutes                       |
| Protection against one source trying many usernames | not in Georama: a rate limit per ip address in front of it |

Georama doesn't limit per ip address on purpose: behind a proxy all clients share its
address and would block each other. The counters live in the memory of each worker
process, so with several workers the effective limit is the limit times the number of
workers, and a restart resets them.

When a username gets blocked, Georama logs a warning with the username, the remote
address and the `X-Forwarded-For` header as received. These are personal data: keep the
logs only as long as needed and mention the logging in the privacy notice (legitimate
interest in network and information security).

### Cookies and HTTPS

| Situation                                                          | Setting                                                                         |
|--------------------------------------------------------------------|---------------------------------------------------------------------------------|
| Browsers reach Georama with HTTPS, also with TLS ending at a proxy | `DJANGO_SESSION_COOKIE_SECURE=true`, `DJANGO_CSRF_COOKIE_SECURE=true` (default) |
| Plain HTTP, e.g. the stack on `http://localhost:4242`              | both `false` (`compose.yml` does this)                                          |
| Behind a proxy terminating TLS                                     | `DJANGO_SECURE_PROXY_SSL_HEADER=HTTP_X_FORWARDED_PROTO,https`                   |
| The proxy doesn't send HSTS itself                                 | `DJANGO_SECURE_HSTS_SECONDS`, e.g. `31536000`, together with the line above     |
| Shorter sessions, e.g. shared workstations                         | `DJANGO_SESSION_COOKIE_AGE` in seconds, e.g. `28800` (a working day)            |

The secure flag is about the connection between the browser and the first server it
talks to. The hop from a proxy to Georama may be plain HTTP.

### Organisation access

An organisation without public access (`GEORAMA_ORGANISATION_GLOBAL_PUBLIC_ACCESS=false`
for the global one, the setting of the organisation otherwise) is only open to superusers
and to users with an active membership of it. A user with an inactive membership is
refused with a message that an administrator needs to approve it. Memberships are managed
in the admin (Memberships, filter "active").

In an organisation with public access everybody gets in, whatever the state of their
membership.

The state of a membership also decides whether the permissions on objects (themes, layers,
...) count. They only apply to superusers and to users with an active membership of the
organisation. Without one, a user is treated as anonymous: they only see the public objects,
and the permissions they were assigned are kept but have no effect until
the membership is activated.

How memberships are created depends on how the user signs in:

- **OIDC users**: logging in through the identity provider automatically creates a
  Membership for the organisation of the requested host if the user does not have one yet.
  By default (`GEORAMA_ORGANISATION_OIDC_AUTO_APPROVE_MEMBERSHIP=false`), new memberships
  are created inactive (pending approval by an administrator).
- **Local users**: Local users have to be assigned Memberships manually in the admin.

### Identity provider

#### `GEORAMA_OIDC_CLIENT_ID` and `GEORAMA_OIDC_SECRET`

| Situation                | Setting                                                                |
|--------------------------|------------------------------------------------------------------------|
| A provider is configured | `GEORAMA_OIDC_CLIENT_ID` is required, Georama doesn't start without it |
| Public client with PKCE  | `GEORAMA_OIDC_SECRET` empty (default)                                  |
| Confidential client      | `GEORAMA_OIDC_SECRET` set to the client's secret                       |

#### `GEORAMA_OIDC_EMAIL_AUTHENTICATION`

| Situation                                                                                         | Setting           |
|---------------------------------------------------------------------------------------------------|-------------------|
| The provider can't be trusted to verify emails, or people register there themselves               | `false` (default) |
| The provider verifies emails and accounts are created by an administrator (e.g. company Keycloak) | `true`            |

#### `GEORAMA_OIDC_USERNAME_CONFLICT`

| Situation                                                                          | Setting            |
|------------------------------------------------------------------------------------|--------------------|
| Usernames at the provider can be chosen freely                                     | `suffix` (default) |
| The provider's usernames are the same people as the local ones and can't be chosen | `connect`          |

#### `GEORAMA_ORGANISATION_OIDC_AUTO_APPROVE_MEMBERSHIP`

| Situation                                                                           | Setting           |
|-------------------------------------------------------------------------------------|-------------------|
| Anybody who can sign in at the provider shouldn't get in without an approval        | `false` (default) |
| The provider only knows the people who may use Georama (e.g. company Keycloak)      | `true`            |

Logging in through the provider creates the user on first login and creates a membership
of the organisation of the requested host whenever the user does not have one yet. With
`false` the membership is created inactive (pending): the user is refused with a message
that an administrator needs to approve it, until someone activates the membership in the
admin (Memberships, filter "active: No"). Besides the access to organisations without
public access, an inactive membership also disables the object permissions of the user.

This only applies to OIDC logins; local users must be assigned memberships manually.

See [Organisation access](#organisation-access) for details on memberships and what the
approval covers.

#### `GEORAMA_GEOGIRAFE_SUPERUSER_ENABLED`

| Situation                                                     | Setting              |
|---------------------------------------------------------------|----------------------|
| Production                                                    | `false` (default)    |
| Development, administrators test GeoGirafe with their account | `true` (Dev default) |

#### `GEORAMA_OIDC_TIMEOUT_SECONDS` and `GEORAMA_OIDC_RETRY_SECONDS`

| Situation                    | Setting                                             |
|------------------------------|-----------------------------------------------------|
| Provider in the same network | timeout `5` (default) or less, retry `30` (default) |
| Slow or remote provider      | timeout a few seconds more                          |

With `GEORAMA_OIDC_EMAIL_AUTHENTICATION=false`, a person with a local account who signs
in
through the provider for the first time, with the same email, gets a form to complete
the
signup with another email. Georama logs a warning in that case. The user list of the
admin has the filter "provider account: not linked" which shows the local accounts
concerned. Once linked, later logins find the account by the provider's user id.

Logging out of Georama ends Georama's session only, not the one at the provider. The
lifetime of the provider's session is configured there (in Keycloak the realm's session
timeouts).

### Upgrading

These defaults changed and need a look when an existing installation is upgraded:

- HTTP Basic is off. Installations where QGIS uses username and password set
  `GEORAMA_BASIC_AUTH_ENABLED=true`.
- The cookies are sent over HTTPS only. Installations on plain HTTP set both
  `DJANGO_*_COOKIE_SECURE=false`.
- `GEORAMA_OIDC_CLIENT_ID` has no default anymore, and `GEORAMA_OIDC_SECRET` defaults to
  empty. Installations with a provider set both explicitly.
- Signing in by email is off (`GEORAMA_OIDC_EMAIL_AUTHENTICATION`). Check the admin
  filter
  "provider account: not linked" for local accounts which would be affected.
- Superusers can't use GeoGirafe with their token
  (`GEORAMA_GEOGIRAFE_SUPERUSER_ENABLED`).
- GeoGirafe tokens no longer open a session in Georama.
- `GEORAMA_ORGANISATION_GLOBAL_PUBLIC_ACCESS_BYPASS_TARGETS` was renamed to
  `GEORAMA_ORGANISATION_MEMBERSHIP_EXEMPT_VIEWS`. Installations which set it need to rename the
  variable. The listed views are reachable without an organisation membership on all organisations.

## Health probing

Probes (compose, kubernetes, load balancers) use `/health/` and only need the status
code: `200` healthy, `503` not, see [User Endpoints](endpoints.md#health). The compose
file already probes it from inside the container.

- A reverse proxy which replaces the body of `5xx` answers with its own error page
  (nginx `proxy_intercept_errors`, a Traefik errors middleware) has to let `/health/`
  through unchanged, otherwise humans see the proxy page instead of the health page.
- The health page is public, also when the global organisation is not. Restrict it at
  the reverse proxy if that is not wanted.
- Set `connect_timeout` in `GEORAMA_DB_OPTIONS` (e.g. `{"connect_timeout": 3}`), so a
  database which does not answer at all is reported as down fast.

