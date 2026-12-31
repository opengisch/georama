---
icon: lucide/link
---

# User Endpoints

Georama publishes its content through five endpoints. The URLs below use the local
development stack on `http://localhost:4242`.

| Endpoint  | Service                            | URL                                  | Trailing slash |
|-----------|------------------------------------|--------------------------------------|----------------|
| Maps      | WMS 1.3.0                          | <http://localhost:4242/maps/ows>     | **optional**   |
| WebGIS    | WMS 1.3.0 (for GeoGirafe)          | <http://localhost:4242/webgis/ows>   | **optional**   |
| Features  | OGC API - Features                 | <http://localhost:4242/features/api> | **none**       |
| WebGIS    | OGC API - Features (for GeoGirafe) | <http://localhost:4242/webgis/api>   | **none**       |
| Processes | OGC API - Processes                | <http://localhost:4242/processes>    | **none**       |

!!! warning "Trailing slash"

    `APPEND_SLASH` is disabled, Georama does not redirect between both forms. A URL with
    the wrong trailing slash answers with `404`. This also applies to the paths below
    `features/api` and `webgis/api`, e.g. `features/api/collections/<collection_id>/items`,
    and to the REST routes (themes, translations, short URLs and everything below
    `manage`, e.g. `webgis/themes/geogirafe` or `integration/manage/projects/<id>`). The
    paths of `processes`, including its management, end without a slash, see
    [Processes](../processes.md).

The processes endpoint is described on its own page, see [Processes](../processes.md).

## WebGIS OGC API - Features

GeoGirafe edits the features of a theme through `webgis/api`. Every layer of a theme
which is based on a vector datasource is a collection there, including datasources
without geometry, which are used as lookup tables. Raster layers are not.

The collection id is the name GeoGirafe knows the layer by from the WMS and WFS of the
WebGIS, the layer identifier prefixed with an underscore (`_<layer id>`). The plain
layer identifier is accepted as well.

Reading follows the view permission of the theme, like the WMS does. Writing needs the
create, update or delete permission on the theme. A public theme can be read by
everybody, but it never allows anybody to write (same as for features endpoints).

## Writing through OGC API - Features

On `features/api` and `webgis/api` the create, update and delete permissions are granted
one by one. Each write method needs its own permission:

| Method   | Path                                     | Permission |
|----------|------------------------------------------|------------|
| `POST`   | `collections/<collection_id>/items`      | create     |
| `PUT`    | `collections/<collection_id>/items/<id>` | update     |
| `DELETE` | `collections/<collection_id>/items/<id>` | delete     |

A client finds out what it may do in two ways, both list only the granted write methods
of the requesting user:

- the `Allow` header of an `OPTIONS` request on the items or on a single item, e.g.
  `HEAD, GET, PUT` for a user who may update but not delete.
- the OpenAPI document (`openapi`), which contains the write operations of a collection
  only where the user holds the matching permission.

Only layers on a PostgreSQL datasource can be written. Layers on files (GeoPackage,
Shapefile, File Geodatabase) are read only, whatever permissions are granted.

!!! warning "Missleading Permission management"

    This is a missmatch currently with the object permission gui of Georama where such layers
    can be granted full CRUD. We keep it that way because soon also filebased formats are
    supported.

Requests to `<org>.localhost:4242` are served for the organisation `<org>`, see
[Environment Variables](environment.md#georama).

## Health

<http://localhost:4242/health/> tells whether Georama, its database, the Flytower queue and
at least one Flytower worker are up. It needs no login and works on every organisation
subdomain. It answers `200` when everything is up and `503` otherwise, as JSON
(`?f=json`, the default) or as an HTML page (`?f=html`). The alive workers are listed
with their id and the time of their last heartbeat, nothing more.
