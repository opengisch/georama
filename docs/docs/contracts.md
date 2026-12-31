---
icon: lucide/handshake
---

# Contracts With the Neighbours

Georama lives between two neighbours. On one side Flytower renders the
maps and
exports the projects, on the other side GeoGirafe shows them to the users in the
browser.
Georama does not share code with either of them at runtime, it only agrees with them on
the
shape of what goes over the fence. These agreements are the contracts, and this page
tells
which ones exist, where they are pinned and who looks after them.

```mermaid
flowchart LR
    flytower["Flytower<br/>worker / exporter"]
    georama["Georama"]
    gg["GeoGirafe<br/>viewer"]
    georama <-->|" jobs on the Redis queue<br/>(Flytower interface dataclasses) "| flytower
    georama -->|" themes.json, translations,<br/>short URLs, WMS / WFS / OGC API "| gg
    georama -.->|" config.json, mounted<br/>into the viewer image "| gg
```

| Contract                        | Pinned in                                   | Checked by CI |
|---------------------------------|---------------------------------------------|---------------|
| Flytower interface on the queue | `pyproject.toml`, `uv.lock`, `compose.yml`  | yes           |
| GeoGirafe `themes.json`         | the format Georama writes, the viewer image | no            |
| GeoGirafe `config.json`         | `geogirafe/config.json`, the viewer image   | no            |

## Flytower: The Queue

Georama does not render a single map itself. It puts jobs on a Redis queue and waits
until a
Flytower worker or exporter picks them up and writes the answer back. Both sides never call
each
other, they only agree on the shape of the jobs: the dataclasses of the Flytower interface.
That
interface is the contract on the queue, and Georama is rather strict about which Flytower it
signs
that contract with.

### Three Spots, One Flytower

The Flytower a Georama version runs with is written down in three places:

| Spot                                | What it pins                                                                                          | Example of a release pin          |
|-------------------------------------|-------------------------------------------------------------------------------------------------------|-----------------------------------|
| `pyproject.toml`                    | the Flytower package Georama dispatches jobs with                                                     | `flytower.git@v1`                 |
| `compose.yml`, the worker services  | the image that renders the jobs and runs the processes (`flytower-worker`, `flytower-process-worker`) | `flytower:1-worker`               |
| `compose.yml`, the exporter service | the image that exports the projects                                                                   | `flytower:1-exporter`             |

`uv.lock` follows `pyproject.toml` and resolves the package pin to one exact Flytower commit.
The
Docker image installs with `uv sync --frozen`, so whatever is in the lock is what ends
up in
Georama.

All three spots have to name the same Flytower state. If the package speaks one version of
the
interface and the worker another, Georama sends a job the worker reads differently, and
the
first one to notice is usually a user staring at an empty map.

### Three Kinds of Pin

The script `.github/scripts/flytower_pin.py` knows three kinds of pin:

| Kind          | Package pin           | Image tags                         | Moves?                             |
|---------------|-----------------------|------------------------------------|------------------------------------|
| Release       | `@v1`                 | `1-worker`, `1-exporter`           | never                              |
| Flytower PR   | `@refs/pull/133/head` | `pr-133-worker`, `pr-133-exporter` | with each push to the Flytower PR  |
| Flytower main | `@main`               | `edge-worker`, `edge-exporter`     | with each merge into Flytower main |

Only the release stands still. The other two are moving targets, and that is the whole
point of
the story.

### Why Main Is Not a Pin

Pinning `@main` looks like the friendliest choice: always the newest Flytower, no release to
wait
for. It is a trap with a nice view, though:

- **The package stands still, the images do not.** `uv lock` freezes `@main` to the
  commit Flytower
  main had at that moment. The `edge-worker` and `edge-exporter` images are rebuilt on
  every
  merge into Flytower main. The morning after, the package in Georama and the worker in
  compose
  already speak two different versions of the interface, and no check in Georama notices
  it.
- **A release could not be rebuilt.** A Georama release on `@main` would ship whatever
  Flytower main
  was that day. A month later nobody can tell which Flytower belongs to it, and nobody can
  build it
  again the same way.
- **The release notes would have nothing to say.** Each Georama release opens with a
  block
  answering "which Flytower do I run with this Georama", written by
  `.github/scripts/flytower_release_note.py`. That answer only exists for a Flytower release.

A Flytower PR pin has the same problems, it just moves less often.

```mermaid
flowchart LR
    pin["pyproject.toml @main"] -->|uv lock| lock["uv.lock: Flytower main at commit A"]
    lock -->|uv sync - - frozen| georama["Georama image"]
    flytowermain["Flytower main"] -->|each merge| edge["edge-worker / edge-exporter"]
    flytowermain -.->|" commit B, C, ... "| edge
    georama <-->|" jobs on the queue "| edge
```

Georama stays on commit A, the edge images went on to B and C.

### What the CI Checks

Three workflows look after the pin, each at its own moment:

| Workflow                     | When                              | What it demands                                                    |
|------------------------------|-----------------------------------|--------------------------------------------------------------------|
| `flytower-version.yaml`      | every push and every PR to `main` | the three spots agree, `uv.lock` matches `pyproject.toml`          |
| `flytower-release-gate.yaml` | PRs to `main`                     | a draft may pin anything, a ready PR pins a release                |
| `release.yml`                | a Georama release                 | the pin is consistent and a release, before any image is published |

On a push to `main` itself `flytower-version.yaml` also demands a release, so a pin that
slipped
past the gate, e.g. by a bypass, still turns red there.

The gate tells you what it found:

```text
pyproject.toml package: @main
compose.yml worker: edge-worker
compose.yml exporter: edge-exporter
::error::pinned to Flytower main, release Flytower and bump the pin to it
```

### Working Against an Unreleased Flytower

None of this forbids working with an unreleased Flytower, it only keeps it out of `main`:

1. Open the Georama PR as a **draft** and pin the Flytower PR (`@refs/pull/<n>/head`,
   `pr-<n>-worker`, `pr-<n>-exporter`) or Flytower main (`@main`, `edge-worker`,
   `edge-exporter`).
   The gate passes with a notice that the pin has to become a release before the merge.
2. Run `uv lock` and commit `uv.lock` together with the pin, otherwise
   `flytower-version.yaml`
   reports a stale lock.
3. Once the Flytower change is merged, release Flytower.
4. Bump all three spots to that release, run `uv lock` again, commit and mark the PR as
   ready.

For local development there is no need to touch the pin at all:
`compose.dev_with_flytower.yml`
mounts your Flytower checkout from `LOCAL_FLYTOWER_SOURCES` into Georama, where the entrypoint
swaps the
locked Flytower for it, and builds the worker and exporter images from the same sources.

### Following Flytower Main Without Pinning It

Two places already follow Flytower main, so `main` of Georama never has to:

- **The edge image.** `edge_image.yml` builds the Georama edge image on every push to
  `main`
  and points Flytower to `@main` just for that build, without committing it. The release pin
  in
  `pyproject.toml` stays for releases and PR images.
- **The compatibility run.** `flytower-compat.yaml` runs the Georama test suite against the
  sources
  of Flytower main every Monday morning, and on demand against any Flytower ref, e.g. `v2` or
  `refs/pull/<n>/head`. It is the early warning before a Flytower release, not a pin.

## GeoGirafe: themes.json and config.json

GeoGirafe is a separate static application. It is served by its own image and knows
nothing
about Georama except two things: where to fetch its content from, and what that content
looks
like. Both are contracts, just quieter ones than the queue.

### themes.json: Georama Writes, GeoGirafe Reads

Everything GeoGirafe shows comes from Georama over HTTP:

| What              | Endpoint                               | Format                                                 |
|-------------------|----------------------------------------|--------------------------------------------------------|
| Themes            | `webgis/themes/geogirafe`              | `themes.json`                                          |
| Translations      | `webgis/themes/translation/<language>` | the titles of themes and layers, keyed by the language |
| Short URLs        | `webgis/short`                         | the share links of GeoGirafe                           |
| Maps and features | `webgis/ows`, `webgis/api`             | WMS 1.3.0, WFS 2.0.0, OGC API - Features               |

The OGC services are described in [User Endpoints](get_started/endpoints.md).

The `themes.json` is the heart of it. Georama builds it from the dataclasses as
GeoGirafe
reads/understands it. The OGC services are standards and change
rarely, the `themes.json` is a format GeoGirafe owns and may extend or change with any
release.

### config.json: Georama Ships It, GeoGirafe Reads It

The configuration of the viewer lives in this repository, in `geogirafe/config.json` and
`geogirafe/config.mobile.json`. `compose.yml` mounts both into the viewer image. The
file ties
both sides together:

- it points GeoGirafe to the Georama endpoints above (`themes.url`,
  `languages.translations`,
  `share.getUrl` and `share.createUrl`),
- it names the OpenID Connect issuer and client (`oauth`) whose tokens Georama accepts,
- its keys and their meaning are defined by GeoGirafe, by the very version of the viewer
  image
  it is mounted into.

So the file is written by Georama but its schema belongs to GeoGirafe. A key that is
renamed in
a new viewer version is simply ignored by the old file, and the viewer falls back to its
default
without a word.

### One Pin, Nobody Watching

The GeoGirafe side is pinned in one spot only, the viewer image in `compose.yml`:

```yaml
geogirafe:
  image: geogirafe/viewer:1.3.0-dev.3079206142
```

That tag is the version of GeoGirafe the `themes.json` format and the `config.json` are
made
for. Unlike the Flytower pin, no workflow checks this today: there is no gate for the image
tag, no
test of the `themes.json` against the viewer and no validation of `config.json` against
the
schema of the viewer. If GeoGirafe changes one of them, nothing in Georama turns red,
and the
first one to notice is again a user, this time looking at an empty layer tree.

Until a check exists, bumping the viewer image is a manual job:

1. Read the changelog of GeoGirafe between the old and the new version, look for changes
   to
   `themes.json` and to the configuration.
2. Compare `geogirafe/config.json` with the example configuration of the new version and
   carry
   over renamed or new keys.
3. Start the composition and walk through the viewer: themes load, the layer tree shows
   the
   translated titles, a share link opens, a login works and editing a feature saves.
4. Change the image tag in `compose.yml` together with any adaptation of the
   `themes.json`
   dataclasses or of `config.json`, in one PR, so the pieces of the contract travel
   together.
