# 08 — How the local stack is wired

Start the stack from the repository root with `docker compose up --build`.
Open [the UI](http://localhost:3000) to sign in, write a note, and attach an
image. The browser talks to one origin; the API talks to both data stores.

```mermaid
flowchart TB
    Browser["Browser"] -->|"localhost:3000"| UI["nginx · Web UI"]
    Client["curl or Swagger"] -->|"localhost:8000"| API
    subgraph Compose["Docker Compose"]
        subgraph Default["Default network"]
            UI -->|"/api/* and /healthz"| API["FastAPI"]
            API -->|"clickhouse:8123"| DB[("ClickHouse 26.3")]
        end
        subgraph Media["Internal media network"]
            Store[("MinIO · no host port")]
        end
        API -->|"minio:9000"| Store
        DB --- Data[("chdata volume")]
        Store --- Images[("image_data volume")]
    end
```

| Component | What it does |
| --- | --- |
| `ui` | Builds the TypeScript app, serves it from nginx, and forwards `/api/` and `/healthz` to `api:8000`. Browser calls stay same-origin. |
| `api` | Checks sign-in and note permissions. It starts after ClickHouse passes its health check, then applies [idempotent schema statements](../api/db/schema.sql). It checks MinIO when an image operation needs it. |
| `clickhouse` | Stores accounts, teams, membership events, and every note revision. Compose publishes its HTTP (`8123`) and native (`9000`) ports for local tools. |
| `minio` | Stores image bytes in a private bucket. Only the API joins its internal Docker network; MinIO has no published host port. Its container port `9000` is unrelated to ClickHouse's host port `9000`. |

The data volumes have separate jobs. `chdata` stores note text and image
references; `image_data` stores the images themselves. Back up and test restores
of both. Keeping only the database would leave old notes pointing to missing
images. `/healthz` is an API **liveness** check, not proof that both stores are
healthy. Published ports and built-in credentials are for local development.

## What happens when someone opens a private image

Upload is allowed only on a saved, live note the user can access. The API
validates JPEG, PNG, or WebP bytes and re-encodes them without metadata before
writing `notes/{note_id}/{image_id}` to MinIO. A note revision stores a Markdown
reference (`note-image:{note_id}/{image_id}`), not the bytes or a signed URL.

```mermaid
sequenceDiagram
    actor Browser
    participant Proxy as nginx
    participant API as FastAPI
    participant DB as ClickHouse
    participant Store as MinIO

    Browser->>Proxy: Request URL with token
    Proxy->>API: Forward request
    API->>DB: Check user and note access
    API->>Store: Check image exists
    API-->>Proxy: Signed API URL (60s)
    Proxy-->>Browser: Return URL
    Browser->>Proxy: Fetch URL with token
    Proxy->>API: Forward request
    API->>DB: Resolve signed-in user
    API->>API: Verify link for this viewer
    alt Link is valid
        API->>DB: Recheck note history access
        alt Viewer still has access
            API->>Store: Fetch image bytes
            API-->>Proxy: Image bytes
            Proxy-->>Browser: Return image
        else Access revoked
            API-->>Proxy: Deny access
        end
    else Link invalid or expired
        API-->>Proxy: Deny access
    end
```

The signature binds the **viewer, note, image, and expiration**. The URL points
to the API, not to MinIO. A teammate removed after a link was issued cannot use
it, even before expiry. Deleting a note still allows an authorized viewer to
read its history and images. Deleting the team closes access to both. Images
are not automatically deleted when a revision stops referencing them.

## Where settings come from

- **Compose:** no env file is required for local defaults. Compose resolves
  `${...}` from the shell or a project-root `.env` (or `--env-file`), then passes
  only the variables wired in [`docker-compose.yml`](../docker-compose.yml) to
  containers. `MINIO_ENDPOINT` is set to `minio:9000` in the file; placing a
  different value in the root `.env` alone will not override it.
- **Direct API run:** from `api/`, copy [`api/.env.example`](../api/.env.example)
  to `.env` if you need overrides. [API settings](../api/config.py) use that file
  and the process environment. Image storage must be configured separately for
  a direct run; the API otherwise has no object-store endpoint.

See [deployment next steps](./10-deployment-next-steps.md) for the proposed
company-infrastructure setup.
