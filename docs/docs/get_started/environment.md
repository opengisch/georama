---
icon: lucide/settings
---

# Environment Variables

Georama is configured through environment variables. This page lists them, first the
**required** ones and then the **optional** ones, and explains what each one does in
**development** and in **production**.

## How the Configuration Works

The Django settings (`src/georama/settings.py`) are built with
[django-configurations](https://django-configurations.readthedocs.io/). They define
several configuration classes, and `DJANGO_CONFIGURATION` selects which one is active:

| Configuration | Used for                                                                 |
|---------------|--------------------------------------------------------------------------|
| `Dev`         | Local development (`DEBUG` on, permissive defaults, profiling with Silk) |
| `Prod`        | Production (`DEBUG` off, static files served by ServeStatic)             |
| `Test`        | The test suite (selected by `pytest` through `--dc=Test`)                |
| `Static`      | Only used while building the production image, to run `collectstatic`    |

`Base` holds the restrictive defaults shared by all configurations, so most values have
to be set explicitly in production. `Dev` provides defaults for the values which are the
same on every developer machine (e.g. allowed hosts and origins), the values which
depend on the services of the stack (e.g. the Flytower and database addresses) are set by
`compose.yml`.

Each setting reads an environment variable named `<PREFIX>_<SETTING>`. The prefix is
`DJANGO` for settings of Django and Django apps (e.g. `DJANGO_SECRET_KEY`,
`DJANGO_CORS_ALLOWED_ORIGINS` for django-cors-headers) and `GEORAMA` for Georama
settings (e.g. `GEORAMA_DB_NAME`). Settings shared with other applications are read
without prefix (e.g. `FLYTOWER_REDIS_URL`, also read by Flytower).

### Environment Files

| File           | Purpose                                                                    |
|----------------|----------------------------------------------------------------------------|
| `.env.example` | Template for the Docker Compose stack, prod like (default) or dev variants |
| `.env`         | Your actual configuration, read by Docker Compose (not committed to git)   |

Docker Compose only passes the variables to the containers which the compose files
reference. The values of the stack (e.g. `GEORAMA_FLYTOWER_EXPORTER_URL`) are set directly in
`compose.yml`, `.env` provides the secrets and the variant specific values. For
production, see the [example](#production-example) below.

## Required Variables

### Django

`DJANGO_CONFIGURATION`
: Selects the configuration class (`Dev` or `Prod`).

    - **Dev**: `Dev`, set by `compose.dev.yml` (`compose.yml` sets `Prod` for the prod
      like stack). Outside of the stack set it explicitly: the ASGI server defaults to
      `Dev`, but the `manage` command defaults to `Prod`, so `uv run manage …` would fail
      without it. The `create_dev_content_*` commands also only run when it is `Dev`.
    - **Prod**: `Prod`. **Mandatory**: the production image starts Gunicorn on the ASGI
      application, which falls back to `Dev` (with `DEBUG` enabled) when this variable
      is missing.

`DJANGO_SECRET_KEY`
: Django's [
`SECRET_KEY`](https://docs.djangoproject.com/en/6.0/ref/settings/#secret-key),
used for signing sessions, CSRF tokens, password reset links, etc.

    - **Dev**: ignored, `Dev` uses a hard-coded insecure key.
    - **Prod**: required and must not be empty. Use a long random value and keep it
      secret, e.g. generated with
      `python -c "import secrets; print(secrets.token_urlsafe(64))"`.

`DJANGO_ALLOWED_HOSTS`
: Host names Georama answers to ([
`ALLOWED_HOSTS`](https://docs.djangoproject.com/en/6.0/ref/settings/#allowed-hosts)),
space separated. A leading dot matches all subdomains, e.g. `.georama.example.com`.

    - **Dev**: not needed, defaults to `.localhost georama.local`.
    - **Prod**: required in practice, e.g. `.georama.example.com`.

    !!! warning "Set it in production, including the subdomains"

        Georama starts without this variable, but the list is then empty and, as `DEBUG`
        is off, Django answers **every** request with a `400 Bad Request`.

        Organisations are served on subdomains of `GEORAMA_ORGANISATION_DOMAIN`
        (e.g. `acme.georama.example.com`), and the host is checked before the
        organisation is resolved: use a leading dot (`.georama.example.com`) so that
        they are accepted too.

`DJANGO_CSRF_TRUSTED_ORIGINS`
: Origins trusted for unsafe requests (POST, PUT, …)
([
`CSRF_TRUSTED_ORIGINS`](https://docs.djangoproject.com/en/6.0/ref/settings/#csrf-trusted-origins)),
space separated, with scheme, e.g. `https://georama.example.com`.

    - **Dev**: optional, defaults to the local Georama and GeoGirafe addresses
      (`http://localhost:4242`, `http://localhost:9308`, `https://localhost:9309`, …).
    - **Prod**: required (may be empty, but then cross-origin forms are rejected).

### Database

The connection to the PostgreSQL / PostGIS database. In the stack, `compose.yml` also
uses `GEORAMA_DB_USER`, `GEORAMA_DB_PW` and `GEORAMA_DB_NAME` to initialise the
`georama-db` service, and refuses to start if they (or `GEORAMA_DB_OPTIONS`) are
missing.

PostgreSQL 15 or newer is required. The stack ships `postgis/postgis:17-3.5`.

| Variable          | Purpose           | Stack                                              | Prod               |
|-------------------|-------------------|----------------------------------------------------|--------------------|
| `GEORAMA_DB_NAME` | Database name     | `postgres` (`.env.example`)                        | Your database name |
| `GEORAMA_DB_USER` | Database user     | `postgres` (`.env.example`)                        | Your database user |
| `GEORAMA_DB_PW`   | Database password | `test` (`.env.example`)                            | A strong password  |
| `GEORAMA_DB_HOST` | Database host     | `georama-db`, the compose service (`compose.yml`)  | Your database host |
| `GEORAMA_DB_PORT` | Database port     | `5432`, inside the compose network (`compose.yml`) | Usually `5432`     |

!!! warning

    The values of `.env.example` are placeholders for development: don't use them, in
    particular the password, for a deployment.

### Flytower

`GEORAMA_FLYTOWER_EXPORTER_URL`
: Full URL of the Flytower exporter endpoint. Georama `POST`s the path of a QGIS project to
it when a project is imported, and receives the project description back.

    - **Dev**: set by `compose.yml` to `http://flytower-exporter:5000/export`, no need to
      put it in `.env`.
    - **Prod**: required. Use the full endpoint, including the `/export` path, e.g.
      `http://flytower-exporter:5000/export`.

`FLYTOWER_REDIS_URL`
: URL of the Redis instance used as job queue between Georama and the Flytower rendering
workers (`flytower-worker`) and process workers (`flytower-process-worker`). Note that this variable has **no** `GEORAMA_` prefix: it is
shared with Flytower, which reads the same name.

    - **Dev**: set by `compose.yml` to `redis://flytower-redis:6379`, for Georama and the
      Flytower workers.
    - **Prod**: required, e.g. `redis://flytower-redis:6379`. It must point to the same Redis
      as the Flytower workers.

### Georama

`GEORAMA_ORGANISATION_DOMAIN`
: The domain Georama runs on. The organisation middleware compares the requested host
with it to find the organisation: a request to `<org>.georama.example.com` is served
for the organisation whose domain is `<org>`, a request to the domain itself is
served for the global organisation. If Georama already runs under a subdomain,
include it, e.g. `sub.example.com`.

    - **Dev**: ignored, hard-coded to `localhost` (use `<org>.localhost:4242`).
    - **Prod**: required.

`GEORAMA_WEBGISURL`
: Public URL of the GeoGirafe viewer. It is used for the link on the home page, to
build the theme URLs, and to validate URLs given to the WebGIS API (they must start
with it).

    - **Dev**: set by `compose.yml` to `https://localhost:9309`, the `geogirafe` compose
      service.
    - **Prod**: required, e.g. `https://map.example.com`.

`DJANGO_CORS_ALLOWED_ORIGINS`
: Origins allowed to call the API from a browser
([django-cors-headers](https://github.com/adamchainz/django-cors-headers#cors_allowed_origins-sequencestr)),
space separated. Typically the GeoGirafe URL.

    - **Dev**: optional, defaults to the local GeoGirafe addresses.
    - **Prod**: required (may be empty, but then browsers block cross-origin calls,
      e.g. from GeoGirafe).

`GEORAMA_DATA_INTEGRATION_ROOT`
: Directory containing the QGIS projects and their data, with one sub-folder per
organisation (the global organisation folder is created at startup). Flytower must see the
same files.

    - **Dev**: set by `compose.yml` to `/io/data`, where `LOCAL_PROJECTS` (default
      `./tests/resources/projects`) is mounted in Georama and the Flytower services.
    - **Prod**: required, but already set to `/io` by the production image: mount your
      projects volume there, or override the variable.

## Optional Variables

### Georama

| Variable                                                   | Default                                | Purpose                                                                                                                          |
|------------------------------------------------------------|----------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| `GEORAMA_LOG_LEVEL`                                        | `INFO` (Dev: `DEBUG`)                  | Log level of Georama (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`, case insensitive).                                        |
| `GEORAMA_SITE_TITLE`                                       | `Georama`                              | Title displayed in the templates.                                                                                                |
| `GEORAMA_ORGANISATION_GLOBAL_PUBLIC_ACCESS`                | `true`                                 | Whether the global organisation (the bare `GEORAMA_ORGANISATION_DOMAIN`) is accessible without being logged in.                  |
| `GEORAMA_ORGANISATION_NOT_AUTHENTICATED_TARGET`            | `core:login`                           | Name of the view anonymous users are redirected to when they access a non public organisation.                                   |
| `GEORAMA_ORGANISATION_OIDC_AUTO_APPROVE_MEMBERSHIP`        | `false`                                | Activate memberships created on OIDC login right away. Otherwise an administrator has to approve before a user can access a non-public organisation or use their object permissions. |
| `GEORAMA_ORGANISATION_MEMBERSHIP_EXEMPT_VIEWS`             | _empty_                                | Space separated view names reachable without organisation membership. **Use with caution**, it may expose data.                  |
| `GEORAMA_DATA_INTEGRATION_GLOBAL_ORGANISATION_FOLDER`      | `global`                               | Name of the global organisation folder inside `GEORAMA_DATA_INTEGRATION_ROOT`.                                                   |
| `GEORAMA_JOB_TIMEOUT`                                      | `1000`                                 | Timeout of the rendering jobs sent to Flytower through Redis, **_in seconds_**.                                                  |
| `GEORAMA_WEBGIS_OGC_SERVER_NAME`                           | `georama.webgis`                       | Name of the Georama OGC server in the `themes.json` served to GeoGirafe.                                                         |
| `GEORAMA_LIST_PAGE_SIZES`                                  | `10 25 50 100 200 500`                 | Page sizes proposed in the lists of the user interface.                                                                          |
| `GEORAMA_MAPS_OGC_OTHER_CRS`                               | `EPSG:3857 EPSG:4326`                  | Space separated crs (e.g. EPSG codes) offered by the WFS of the maps app besides the layer crs (OtherCRS), resolved by Flytower. |
| `GEORAMA_WEBGIS_OGC_OTHER_CRS`                             | `EPSG:3857 EPSG:4326`                  | Same as `GEORAMA_MAPS_OGC_OTHER_CRS` for the WFS of the webgis app.                                                              |
| `GEORAMA_FEATURES_REPRESENT_VALUES`                        | `true`                                 | OGC API - Features items show the label of ValueMap fields, as QGIS Server does. Writes take the stored value.                   |
| `GEORAMA_DOCUMENTATION_URL`                                | `https://opengisch.github.io/georama/` | Georama docs url which is used in the templates.                                                                                 |

### Processes

The settings of the [Processes](../processes.md) app.

| Variable                                 | Default                                           | Purpose                                                                                                    |
|------------------------------------------|---------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| `GEORAMA_PROCESSES_OUTPUT_DIR`           | `/io/process_output`                              | Where the directory the process workers write the job files to is mounted, Georama serves them from there. |
| `GEORAMA_PROCESSES_SYNC_EXECUTE_TIMEOUT` | `10`                                              | Seconds a synchronous execution waits for the job before it answers like an asynchronous one.              |
| `GEORAMA_PROCESSES_JOB_EXPIRE`           | `86400` (one day)                                 | Seconds a job and its files are kept after it was created.                                                 |
| `GEORAMA_PROCESSES_JOB_POLL_INTERVAL`    | `2`                                               | Seconds the job page waits before it asks for the state of a running job again.                            |
| `GEORAMA_PROCESSES_LANDING_DESCRIPTION`  | `QGIS processing algorithms published by Georama` | Description on the landing page of the processes API.                                                      |

### Database Tuning

| Variable                                 | Default                                  | Purpose                                                                                                                                                                                |
|------------------------------------------|------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `GEORAMA_DB_OPTIONS`                     | `{"pool": False}`                        | Driver [`OPTIONS`](https://docs.djangoproject.com/en/6.0/ref/databases/#postgresql-notes), e.g. `{"pool": True}` to enable psycopg connection pooling. `.env.example` sets it to `{}`. |
| `GEORAMA_DB_CONN_MAX_AGE`                | `0`                                      | Lifetime of a database connection in seconds (`0` closes it after each request).                                                                                                       |
| `GEORAMA_DB_CONN_HEALTH_CHECKS`          | `true`                                   | Check persistent connections before reusing them.                                                                                                                                      |
| `GEORAMA_DB_DISABLE_SERVER_SIDE_CURSORS` | `true`                                   | Disable server side cursors, needed behind a transaction pooler such as PgBouncer.                                                                                                     |
| `GEORAMA_DB_ENGINE`                      | `django.contrib.gis.db.backends.postgis` | Django database backend. PostGIS is required, there is normally no reason to change it.                                                                                                |

### Security and CORS

| Variable                         | Default                                      | Purpose                                                                                                                                                                                                                                                 |
|----------------------------------|----------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `DJANGO_SECURE_PROXY_SSL_HEADER` | _unset_                                      | **Prod**, behind a reverse proxy terminating TLS: set it to `HTTP_X_FORWARDED_PROTO,https` (comma separated) so that Django knows the original request was HTTPS ([docs](https://docs.djangoproject.com/en/6.0/ref/settings/#secure-proxy-ssl-header)). |
| `DJANGO_CORS_ALLOW_CREDENTIALS`  | `true`                                       | Allow cookies in cross-origin requests.                                                                                                                                                                                                                 |
| `DJANGO_CORS_ALLOW_METHODS`      | `DELETE HEAD GET OPTIONS PATCH POST PUT`     | HTTP methods allowed in cross-origin requests.                                                                                                                                                                                                          |
| `DJANGO_CORS_ALLOW_HEADERS`      | django-cors-headers defaults + `content-crs` | Headers allowed in cross-origin requests.                                                                                                                                                                                                               |
| `DJANGO_CORS_EXPOSE_HEADERS`     | `Allow`                                      | Headers cross-origin clients may read. GeoGirafe reads the OGC API - Features write methods it may use from `Allow`.                                                                                                                                    |
| `DJANGO_SESSION_COOKIE_SECURE`   | `true` (Dev, `compose.yml`: `false`)         | Send the session cookie over HTTPS only. Keep `true` behind HTTPS, also when TLS ends at a proxy. See [Security Settings](production.md#security-settings).                                                                                             |
| `DJANGO_CSRF_COOKIE_SECURE`      | `true` (Dev, `compose.yml`: `false`)         | Same for the CSRF cookie.                                                                                                                                                                                                                               |
| `DJANGO_SESSION_COOKIE_AGE`      | `1209600` (two weeks)                        | Lifetime of a session in seconds.                                                                                                                                                                                                                       |
| `DJANGO_SECURE_HSTS_SECONDS`     | `0` (off)                                    | Send the HSTS header for that many seconds. Needs `DJANGO_SECURE_PROXY_SSL_HEADER` behind a proxy, Django only sends it on requests it knows were HTTPS.                                                                                                |

### Authentication with OpenID Connect

Georama can delegate the login to an OpenID Connect provider (e.g. Keycloak) through
[django-allauth](https://docs.allauth.org/en/dev/socialaccount/providers/openid_connect.html).

| Variable                              | Default                       | Purpose                                                                                                                                                                                            |
|---------------------------------------|-------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `GEORAMA_OIDC_SERVER_URL`             | _unset_                       | URL of the provider, e.g. `https://sso.example.com/realms/<realm>/.well-known/openid-configuration`. Set by `compose.yml` to the `keycloak` service. Without it the login page offers no provider. |
| `GEORAMA_OIDC_CLIENT_ID`              | _unset_ (Dev: `georama-oidc`) | Client id registered at the provider. **Required** with `GEORAMA_OIDC_SERVER_URL`, Georama doesn't start without it. `compose.yml` sets the client of the dev realm.                               |
| `GEORAMA_OIDC_SECRET`                 | _empty_                       | Client secret of a confidential client. Empty for a public client with PKCE, like `georama-oidc` of the dev realm.                                                                                 |
| `GEORAMA_OIDC_NAME`                   | `Keycloak`                    | Name of the provider displayed on the login page.                                                                                                                                                  |
| `GEORAMA_OIDC_PROVIDER_ID`            | `keycloak`                    | Internal identifier of the provider, used in the callback URLs.                                                                                                                                    |
| `GEORAMA_OIDC_OAUTH_PKCE_ENABLED`     | `true`                        | Use PKCE for the authorization code flow.                                                                                                                                                          |
| `GEORAMA_LOGIN_LOCAL_FORM_ENABLED`    | `true`                        | Accept local username/password logins in the browser. With `false` only the provider buttons are shown, also for the admin, see [Login page](local_development/authentication.md#login-page).      |
| `GEORAMA_LOGIN_LOCAL_SIGNUP_ENABLED`  | `false`                       | Let people create a local account themselves, see [Signup](local_development/authentication.md#signup).                                                                                            |
| `GEORAMA_OIDC_EMAIL_AUTHENTICATION`   | `false`                       | The first provider login signs into the existing local account with the same email, if the provider marks the email as verified. See [Security Settings](production.md#security-settings).         |
| `GEORAMA_OIDC_USERNAME_CONFLICT`      | `suffix`                      | GeoGirafe token of a new user whose username exists locally: `suffix` creates a new user with a number appended, `connect` uses the local account.                                                 |
| `GEORAMA_GEOGIRAFE_SUPERUSER_ENABLED` | `false` (Dev: `true`)         | Superusers may use GeoGirafe with their token.                                                                                                                                                     |
| `GEORAMA_OIDC_TIMEOUT_SECONDS`        | `5`                           | Seconds Georama waits for the provider when it checks a GeoGirafe token.                                                                                                                           |
| `GEORAMA_OIDC_RETRY_SECONDS`          | `30`                          | While the provider is unreachable, GeoGirafe tokens are refused and the provider is asked again after these seconds.                                                                               |

### Passwords and HTTP Basic

| Variable                                 | Default               | Purpose                                                                                                                                   |
|------------------------------------------|-----------------------|-------------------------------------------------------------------------------------------------------------------------------------------|
| `GEORAMA_BASIC_AUTH_ENABLED`             | `false` (Dev: `true`) | Accept username and password with every request (HTTP Basic, e.g. QGIS). Off means it isn't loaded at all.                                |
| `GEORAMA_LOGIN_ATTEMPTS_LIMIT`           | `5`                   | Failed password logins per username (login page, admin login, HTTP Basic) until the username is blocked. `0` blocks every password login. |
| `GEORAMA_LOGIN_ATTEMPTS_BLOCKED_MINUTES` | `5`                   | How long the failures count, a blocked username is free again once its oldest failure is older.                                           |

!!! note

    The stack includes a Keycloak instance and `compose.yml` points
    `GEORAMA_OIDC_SERVER_URL` to it, see
    [Authentication](local_development/authentication.md).

### Docker Compose

These variables are only used by Docker Compose, when building the images or starting
the stack. They have no effect on the production image itself.

| Variable                                | Default                          | Purpose                                                                                                                                                                                                                |
|-----------------------------------------|----------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `COMPOSE_FILE`                          | `compose.yml`                    | Variant of the stack: prod like (unset), dev (`compose.yml:compose.dev.yml`) or dev with local Flytower sources (`compose.yml:compose.dev.yml:compose.dev_with_flytower.yml`).                                         |
| `PLATFORM`                              | `linux/amd64`                    | Platform of the services.                                                                                                                                                                                              |
| `LOCAL_PROJECTS`                        | `./tests/resources/projects`     | Directory with the QGIS projects, mounted as `/io/data` in Georama and the Flytower services.                                                                                                                          |
| `HOST_GEORAMA_DB_PORT`                  | `5432`                           | The port which is used to expose georamas db so one can connect directly to inspect tables and data.                                                                                                                   |
| `HOST_FLYTOWER_REDIS_PORT`              | `1234`                           | The port which is used to expose Flytower redis so one can connect directly to inspect content.                                                                                                                        |
| `PG_SERVICE_CONF`                       | `./docker/pg_service.conf`       | PostgreSQL service file, mounted in Georama and the Flytower services (`PGSERVICEFILE`).                                                                                                                               |
| `FLYTOWER_WORKER_REPLICAS`              | `4`                              | Number of Flytower workers (`compose.dev_with_flytower.yml` always runs 1).                                                                                                                                            |
| `FLYTOWER_PROCESS_WORKER_REPLICAS`      | `1`                              | Number of Flytower process workers (`compose.dev_with_flytower.yml` always runs 1).                                                                                                                                    |
| `FLYTOWER_WORKER_LOG_LEVEL`             | `info`                           | Log level of the Flytower workers (`debug`, `info`, …), `debug` in `compose.dev_with_flytower.yml`.                                                                                                                    |
| `FLYTOWER_PROCESS_WORKER_LOG_LEVEL`     | `info`                           | Log level of the Flytower process workers, as above.                                                                                                                                                                   |
| `FLYTOWER_EXPORTER_LOG_LEVEL`           | `info`                           | Log level of the Flytower exporter, as above.                                                                                                                                                                          |
| `FLYTOWER_PROCESS_ALLOWLIST`            | `native:buffer,native:centroids` | Passed to the process workers, the algorithms they serve, see the [worker documentation of Flytower](https://github.com/opengisch/flytower/blob/main/docs/src/usage.worker.cli.md).                                    |
| `FLYTOWER_PROCESS_INTERNAL_ALLOWLIST`   | _empty_                          | Passed to the process workers, the algorithms they serve for Georama only, see the [worker documentation of Flytower](https://github.com/opengisch/flytower/blob/main/docs/src/usage.worker.cli.md).                   |
| `UID`                                   | `1000`                           | **Dev**, **required on Linux** when your ids differ from the default: user id (`id -u`) of the container user, so that files created in the mounted repository belong to you.                                          |
| `GID`                                   | `1000`                           | **Dev**, **required on Linux**, as above: group id (`id -g`) of the container user.                                                                                                                                    |
| `PYTHON_VERSION`                        | `3.12`                           | **Dev**: Python version of the development image.                                                                                                                                                                      |
| `GEORAMA_DEV_AUTOSTART`                 | `1`                              | **Dev**: start Georama in the container (`1`) or let it idle (`0`), e.g. to start it yourself for debugging or in a devcontainer.                                                                                      |
| `LOCAL_FLYTOWER_SOURCES`                | _unset_                          | **Dev with local Flytower sources**, mandatory: absolute path to your local flytower checkout.                                                                                                                         |
| `FLYTOWER_WORKER_DEV_AUTOSTART`         | `1`                              | **Dev with local Flytower sources**: same as `GEORAMA_DEV_AUTOSTART` for the Flytower worker.                                                                                                                          |
| `FLYTOWER_PROCESS_WORKER_DEV_AUTOSTART` | `1`                              | **Dev with local Flytower sources**: as above, for the Flytower process worker.                                                                                                                                        |
| `FLYTOWER_EXPORTER_DEV_AUTOSTART`       | `1`                              | **Dev with local Flytower sources**: as above, for the Flytower exporter.                                                                                                                                              |

## Summary: Dev vs Prod

| Variable                        | Dev                                  | Prod                                    |
|---------------------------------|--------------------------------------|-----------------------------------------|
| `DJANGO_CONFIGURATION`          | `Dev`, set by `compose.dev.yml`      | `Prod` (mandatory)                      |
| `DJANGO_SECRET_KEY`             | ignored                              | **required**, secret                    |
| `DJANGO_ALLOWED_HOSTS`          | default                              | **required** in practice                |
| `DJANGO_CSRF_TRUSTED_ORIGINS`   | default                              | **required**                            |
| `DJANGO_CORS_ALLOWED_ORIGINS`   | default                              | **required**                            |
| `GEORAMA_DB_*`                  | **required** (`.env.example` values) | **required**                            |
| `GEORAMA_FLYTOWER_EXPORTER_URL` | set by `compose.yml`                 | **required**                            |
| `FLYTOWER_REDIS_URL`            | set by `compose.yml`                 | **required**                            |
| `GEORAMA_ORGANISATION_DOMAIN`   | ignored (`localhost`)                | **required**                            |
| `GEORAMA_WEBGISURL`             | set by `compose.yml`                 | **required**                            |
| `GEORAMA_DATA_INTEGRATION_ROOT` | set by `compose.yml`                 | **required**, set to `/io` by the image |
| `GEORAMA_BASIC_AUTH_ENABLED`    | `true`                               | `false`, set `true` for QGIS clients    |
| `DJANGO_*_COOKIE_SECURE`        | `false`                              | `true`                                  |
| `GEORAMA_OIDC_CLIENT_ID`        | `georama-oidc`                       | **required** with a provider            |
| Docker Compose variables        | Linux (`UID`, `GID`) / optional      | not used                                |

### Production Example

```shell title=".env"
DJANGO_CONFIGURATION=Prod
DJANGO_SECRET_KEY=<long-random-secret>
DJANGO_ALLOWED_HOSTS=.georama.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://georama.example.com https://map.example.com
DJANGO_SECURE_PROXY_SSL_HEADER=HTTP_X_FORWARDED_PROTO,https

GEORAMA_DB_NAME=georama
GEORAMA_DB_USER=georama
GEORAMA_DB_PW=<strong-password>
GEORAMA_DB_HOST=db.example.com
GEORAMA_DB_PORT=5432

GEORAMA_ORGANISATION_DOMAIN=georama.example.com
GEORAMA_WEBGISURL=https://map.example.com
DJANGO_CORS_ALLOWED_ORIGINS=https://map.example.com

GEORAMA_FLYTOWER_EXPORTER_URL=http://flytower-exporter:5000/export
FLYTOWER_REDIS_URL=redis://flytower-redis:6379
```
