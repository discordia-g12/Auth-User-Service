# Auth-User-Service

Servicio de usuarios de Discordia: registro de negocio, perfil público, amistades y bloqueos, 2FA, recupero
de contraseña y suspensión de cuentas. Cómo encaja con el resto:
[arquitectura del sistema](https://github.com/discordia-g12/discordia-orchestrator/blob/develop/docs/ARQUITECTURA.md).

Registro, login, contraseñas y tokens son de Auth0. El servicio no valida el JWT: confía en los headers de
identidad que agrega el [Gateway](https://github.com/discordia-g12/Gateway) (Kong)
([ADR-001](docs/ADR-001-identidad-auth0.md)).

## Stack

- **Lenguaje y framework:** Python 3.12, FastAPI.
- **Base de datos:** PostgreSQL con SQLAlchemy async y Alembic.
- **Mensajería:** RabbitMQ, publicando con Transactional Outbox.
- **Externos:** Auth0, Amazon S3 (avatares) y el Redis del Gateway (cuentas suspendidas).

## Requisitos

- Python 3.12 (la versión de la imagen y del CI).
- Docker, para PostgreSQL y, opcionalmente, RabbitMQ.
- Auth0, S3 y Redis son opcionales: sin ellos solo fallan el recupero de contraseña, la subida de avatares y
  la suspensión (`503`).

## Correr en local

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # apunta a Postgres en localhost:5436 y RabbitMQ en localhost:5672
docker run -d --name auth-db -p 5436:5432 \
  -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=auth_db postgres:18-alpine
alembic upgrade head
uvicorn app.main:app --reload --port 8004
```

```bash
curl localhost:8004/livez     # {"status":"alive"}
curl localhost:8004/readyz    # {"status":"ready"} si llega a la base

# Sin Kong adelante, los headers de identidad se mandan a mano
curl -X POST localhost:8004/api/v1/users/me \
  -H 'X-User-Id: auth0|local-test' -H 'X-User-Email: test@example.com' -H 'X-User-Email-Verified: true' \
  -H 'Content-Type: application/json' -d '{"username":"localtest"}'
curl localhost:8004/api/v1/users/me -H 'X-User-Id: auth0|local-test'
```

El servicio no se puede exponer sin Kong adelante: cualquiera podría mandar un `X-User-Id` falso.

**Worker de outbox** (opcional). Publica en RabbitMQ los eventos guardados en la base; sin él, la API anda
igual y los eventos esperan.

```bash
docker run -d --name auth-rabbitmq -p 5672:5672 -p 15672:15672 \
  -e RABBITMQ_DEFAULT_USER=admin -e RABBITMQ_DEFAULT_PASS=admin rabbitmq:3-management-alpine
python -m app.workers.outbox_publisher    # panel de RabbitMQ: http://localhost:15672 (admin / admin)
```

**Con Docker.** La imagen aplica las migraciones y arranca uvicorn en el 8000.

```bash
docker build -t auth-service .
docker run --rm -p 8004:8000 -e DATABASE_HOST=host.docker.internal -e DATABASE_PORT=5436 auth-service
```

Para borrar los contenedores de esta guía: `docker rm -f auth-db auth-rabbitmq`. Para levantar todo el
sistema (Kong en `localhost:8000`), usar el compose de
[discordia-orchestrator](https://github.com/discordia-g12/discordia-orchestrator).

## Configuración

Se lee del entorno o de `.env` (gana el entorno). La tabla muestra los defaults del código, pensados para
contenedores; `.env.example` trae los valores para correr desde el host.

| Variable | Default | Descripción |
|---|---|---|
| `ENVIRONMENT` | `development` | En `development`, SQLAlchemy loguea las consultas |
| `SERVICE_NAME` | `auth-user-service` | Nombre del servicio |
| `DATABASE_HOST` / `DATABASE_PORT` | `auth-db` / `5432` | PostgreSQL |
| `DATABASE_NAME` / `DATABASE_USER` / `DATABASE_PASSWORD` | `auth_db` / `postgres` / `postgres` | Base y credenciales |
| `RABBITMQ_HOST` / `RABBITMQ_PORT` | `rabbitmq` / `5672` | Broker del worker |
| `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | `admin` / `admin` | Credenciales del broker |
| `RABBITMQ_EXCHANGE` | `user.events` | Exchange (topic) de los eventos |
| `AUTH0_DOMAIN` / `AUTH0_CLIENT_ID` | vacío | Tenant y aplicación de Auth0. Sin ellos el recupero responde `503` |
| `AUTH0_DB_CONNECTION` | `Username-Password-Authentication` | Conexión de base de datos de Auth0 |
| `AUTH0_TIMEOUT_SECONDS` | `5.0` | Timeout de las llamadas a Auth0 |
| `AUTH0_MGMT_CLIENT_ID` / `AUTH0_MGMT_CLIENT_SECRET` | vacío | App *Machine to Machine* (`read:users`, `update:users`) para suspender y cambiar contraseñas. Sin ella, `503` |
| `GATEWAY_REDIS_HOST` / `GATEWAY_REDIS_PORT` | `gateway-redis` / `6379` | Redis donde va la lista de suspendidos |
| `GATEWAY_REDIS_TIMEOUT_SECONDS` | `2.0` | Timeout de ese Redis |
| `SUSPENSION_DENYLIST_TTL_SECONDS` | `86400` | Tiene que coincidir con la vida del access token en Auth0 |
| `PASSWORD_RESET_MAX_REQUESTS` / `PASSWORD_RESET_WINDOW_SECONDS` | `3` / `900` | Límite de recuperos por email |
| `PASSWORD_CHANGE_MAX_ATTEMPTS` / `PASSWORD_CHANGE_WINDOW_SECONDS` | `5` / `900` | Límite de intentos de cambio de contraseña por cuenta (cuentan los fallidos) |
| `AWS_REGION` | `us-east-1` | Región del bucket |
| `S3_BUCKET` | vacío | Bucket de avatares. Sin bucket o sin claves, la subida responde `503` |
| `S3_PUBLIC_BASE_URL` | `https://<bucket>.s3.<region>.amazonaws.com` | Base de las URLs públicas |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | vacío | Claves del usuario IAM del servicio (no se commitean) |

## Tests

Los tests usan SQLite en memoria y simulan los servicios externos: no necesitan nada levantado.

```bash
ruff check .             # lint
bandit -r app -ll        # análisis de seguridad
pytest --cov=app         # tests y cobertura (falla por debajo de 85 %)
```

No hay typecheck configurado. Migraciones: `alembic revision --autogenerate -m "..."` crea una (revisarla),
`alembic upgrade head` la aplica y `alembic downgrade -1` deshace la última.

## API

Swagger en `http://localhost:8004/docs` y contrato en `/openapi.json`. Los errores siguen RFC 7807
(`application/problem+json`); los propios se distinguen por `type`, con base `https://discordia.app/problems/`:
`email-not-verified`, `password-reset-throttled`, `invalid-current-password`, `password-rejected`, `password-change-not-available`, `password-change-throttled`, `account-suspended` y `staff-only`.

| Recurso | Qué hace |
|---|---|
| `POST`, `GET /api/v1/users/me` | Alta del perfil (exige email verificado) y perfil propio; `404` = falta crearlo |
| `GET /api/v1/users/resolve-identity` | Id canónico de una identidad federada, por email verificado (lo usa Kong) |
| `POST /api/v1/users/bulk` | Perfiles públicos de varios usuarios |
| `PATCH /api/v1/users/me/profile`, `.../profile/avatar` | Edición del perfil y subida del avatar a S3 |
| `GET /api/v1/users/{user_id}/profile` | Perfil público y relación con quien consulta |
| `/api/v1/users/me/friends`, `/friend-requests`, `/blocks` | Amistades, solicitudes y bloqueos |
| `/api/v1/users/me/2fa/*` | 2FA con TOTP: `status`, `setup`, `activate`, `verify`, `disable`, `recovery-codes`. No interviene en la emisión del token de Auth0: el paso lo piden los clientes |
| `POST /api/v1/users/me/password` | Cambia la contraseña desde ajustes: verifica la actual con Auth0 (`password-realm`), pone la nueva por la Management API (`update:users`) y responde `204`. Solo cuentas de la base de Auth0 (no Google). Cada intento cuenta para un límite por cuenta. Las contraseñas no se guardan ni se loguean |
| `POST /api/v1/auth/password-reset` | Público. Pide a Auth0 el email de recupero, con límite por email |
| `/api/v1/admin/users` | Solo staff: listado, `POST /suspensions`, `DELETE /{user_id}/suspension` y `GET /suspended` |
| `/internal/users/{id}/canonical`, `/internal/relations` | Para Chat. Sin identidad: Kong no las expone y se limitan por red |
| `/livez`, `/readyz` | Proceso vivo y conexión a la base |

Headers de identidad que agrega Kong: `X-User-Id` (obligatorio, `401` si falta), `X-User-Email`,
`X-User-Email-Verified` y `X-User-Role` (`/admin/*` exige `staff`).

### Eventos

Publica en el exchange `user.events`, con el nombre del evento como routing key. La entrega es al menos una
vez: deduplicar por `message_id`. No consume eventos.

| Evento | Cuándo | Payload |
|---|---|---|
| `user.registered` | Alta del perfil | `user_id`, `username`, `email` |
| `user.profile.updated` | Edición del perfil o del avatar | `user_id` y los campos que cambiaron |
| `user.suspended` | Suspensión | `user_id`, `identities`, `reason`, `suspended_by`, `suspended_at` |
| `user.reactivated` | Reactivación | `user_id`, `identities`, `reactivated_by`, `reactivated_at` |

## Deploy

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) corre en push y PR a `main` y `develop`: ruff, bandit,
migraciones contra Postgres y pytest. En cada push publica además la imagen
`ghcr.io/discordia-g12/auth-service:<sha>`, y en `main` la despliega (API y worker) en el nodo edge con el
[workflow del orquestador](https://github.com/discordia-g12/discordia-orchestrator/blob/main/.github/workflows/deploy.yml),
que vuelve a la versión anterior si no queda sana.

## Documentación

| Documento | Tema |
|---|---|
| [ADR-001](docs/ADR-001-identidad-auth0.md) | Identidad delegada en Auth0 y contrato con el Gateway |
| [ADR-002](docs/ADR-002-suspension-usuarios.md) | Suspensión de usuarios y corte de sesiones |
| [ADR-003](docs/ADR-003-avatares.md) | Almacenamiento de imágenes en S3 |
| [ADR-004](docs/ADR-004-ci-cd.md) | Pipeline de CI/CD |
| [ADR-005](docs/ADR-005-transactional-outbox.md) | Transactional Outbox para eventos de dominio |
| [ADR-006](docs/ADR-006-recupero-de-contrasena.md) | Recupero de contraseña con límite por email |
