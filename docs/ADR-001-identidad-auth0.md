# ADR-001: Identidad delegada en Auth0

- **Estado:** Aceptado
- **Fecha:** 10/09/2026 (revisado el 27/09/2026)

## Contexto

La consigna exige contraseñas con hashing adaptativo (BCrypt o Argon2id, costo >= 12), recuperación con
tokens de un solo uso que venzan en 1 hora como máximo, sesiones JWT con refresh, rate limiting contra fuerza
bruta y roles de plataforma (`user` / `staff`) separados de los roles de servidor. Había que definir si este
servicio implementa su propio motor de credenciales o delega la identidad.

Se asume que el requisito de hashing se cumple por delegación en el proveedor de identidad. Si la evaluación
exigiera que el propio servicio lo implemente, hay que reconsiderar la decisión.

## Decisión

Identidad, credenciales y emisión de tokens se delegan en **Auth0**.

- **Auth0** guarda las contraseñas (Discordia no persiste contraseñas ni hashes), resuelve registro, login
  (Authorization Code con PKCE) y recuperación, y emite access tokens RS256. Una Post Login Action
  ([en el Gateway](https://github.com/discordia-g12/Gateway/tree/main/auth0)) niega el login sin email
  verificado y agrega al token los claims de email, verificación y rol.
- **Kong** descarta los headers `X-User-*` que mande el cliente, valida el JWT contra la JWKS de Auth0, escribe
  `X-User-Id`, `X-User-Email`, `X-User-Email-Verified` y `X-User-Role`, y aplica la autorización por rol.
- **Este servicio** guarda el usuario de negocio y su perfil. Trata `X-User-Id` como un identificador opaco,
  vuelve a exigir email verificado al dar de alta (para que nadie reserve un email ajeno si fallan la Action o
  el Gateway) y no almacena el rol, para no tener dos fuentes de verdad.

El modelo depende de que **solo Kong pueda alcanzar el servicio**, porque este no valida el JWT.

## Alternativas descartadas

- **IdP propio con BCrypt y JWT HS256:** más superficie de ataque (hashes en la base, temporización, fuerza
  bruta) y reimplementar recuperación, rotación, enumeración de cuentas y MFA.
- **Backend como proxy de credenciales** (`/register` que llama a Auth0): las contraseñas pasarían por un
  intermediario, contra las prácticas de OAuth2/OIDC, y todo saldría de una sola IP, agotando el rate limit de
  Auth0.

## Consecuencias

- Una filtración de la base no expone contraseñas, y `user_id` y `email` salen del token, nunca del payload.
- Dependencia de Auth0, acotada al Gateway: aguas abajo solo circula un `user_id`. Kong cachea la JWKS, así que
  los tokens firmados con claves conocidas se validan aunque Auth0 no responda.
- Los nombres de los claims tienen que coincidir entre la Action y el Gateway.
- Un access token vale hasta que expira; la suspensión se resuelve en [ADR-002](ADR-002-suspension-usuarios.md).
- **Excepción posterior:** el 2FA TOTP se implementó en este servicio (secretos y códigos de recuperación en
  su base), y `POST /api/v1/users/me/2fa/disable` puede recibir la contraseña y verificarla contra Auth0.

> Pendiente: completar. Falta justificar la excepción del 2FA (o registrarla en un ADR propio).
