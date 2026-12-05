# ADR-002: Suspensión de usuarios y corte de sesiones

- **Estado:** Aceptado
- **Fecha:** 27/09/2026 (revisado el 03/11/2026)

## Contexto

La consigna exige que al suspender a un usuario se invaliden sus sesiones y se lo desconecte de inmediato. Con
[ADR-001](ADR-001-identidad-auth0.md), las sesiones y refresh tokens son de Auth0, los access tokens son JWT
sin estado que Kong acepta hasta que expiran, y los WebSockets de chat y voz solo se autentican al conectar.

## Decisión

| Frente | Mecanismo |
|---|---|
| Tokens nuevos | Bloquear la cuenta en Auth0 (Management API) |
| Access tokens vigentes | Lista de bloqueados en el Redis del Gateway, que Kong consulta después de validar la firma (`403`) |
| Conexiones abiertas | Evento `user.suspended` por el [outbox](ADR-005-transactional-outbox.md); Chat y Voz cierran las conexiones |
| Registro de negocio | `users.is_suspended`, con motivo, fecha y quién suspendió |

- Se bloquean todas las identidades de la persona (el id y sus alias federados).
- La lista tiene una clave por identidad (`suspended:sub:<id>`), con TTL igual a la vida del access token, y
  una por email (`suspended:email:<email>`) sin TTL, que cubre una identidad federada nueva.
- El Redis usa `volatile-lru`, para que la evicción nunca descarte la clave por email.
- La operación es solo para staff. Si falla Auth0 o Redis, no se guarda nada y se reintenta entera.

## Alternativas descartadas

- **Lista por `jti`:** Auth0 no avisa qué tokens emite.
- **`token_revoked_at` comparado con `iat` en cada servicio:** todos tendrían que consultar a este; la lista en
  el perímetro lo resuelve una sola vez.
- **Guardar refresh tokens acá:** contradice ADR-001.
- **Solo expiración corta:** no es inmediato y no corta los WebSockets.

## Consecuencias

- El corte es inmediato en REST y en las conexiones vivas.
- El servicio depende de la Management API de Auth0 y del Redis del Gateway, y Kong suma lecturas de Redis por
  request. Si esa consulta falla, Kong registra el error y no rechaza el pedido.
- El Redis no persiste en disco: si se reinicia, los access tokens ya emitidos de cuentas suspendidas vuelven a
  pasar por Kong hasta vencer (24 h con la vida por defecto). Auth0 sigue sin emitirles tokens y
  `GET /users/me` sigue respondiendo `403`.
- Pendiente de decidir cómo cerrar esa ventana:

| Opción | A favor | En contra |
|---|---|---|
| Recargar la lista desde la base cada tanto (preferida) | La base sigue siendo la fuente de verdad | Queda una ventana de hasta el intervalo |
| Persistir el Redis (AOF y volumen) | Las claves sobreviven | Suma disco en el nodo edge para datos que ya están en la base |
| Acortar la vida del access token (5 a 15 min) | Achica cualquier ventana | Más renovaciones |
