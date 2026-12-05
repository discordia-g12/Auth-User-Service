# ADR-006: Recupero de contraseña a través del servicio, con límite por email

- **Estado:** Aceptado
- **Fecha:** 27/09/2026

## Contexto

La historia "Recupero de contraseña" pide: enlace por email de un solo uso que venza en 1 hora o menos; aviso y
reintento si venció o ya se usó; invalidarlo al cambiar la contraseña; la misma respuesta para un email no
registrado; y límite de frecuencia de envíos. Por [ADR-001](ADR-001-identidad-auth0.md) las contraseñas son de
Auth0, que envía el email y hospeda la página de cambio. Faltaba definir quién dispara el reseteo y dónde se
limita.

## Decisión

Los clientes llaman a un endpoint público de este servicio (`POST /api/v1/auth/password-reset`), que limita y
recién después le pide el reseteo a Auth0. Solo recibe el email.

- No consulta si la cuenta existe: todo pedido aceptado recibe el mismo `202`.
- Límite **por email** en el servicio (3 cada 15 minutos, registrado antes de llamar a Auth0) y **por IP** en
  Kong (5 por minuto, 30 por hora).
- Se guarda el SHA-256 del email normalizado, nunca el email, y tampoco se loguea.
- El enlace, su vencimiento y las pantallas de error los maneja Auth0.

## Alternativas descartadas

- **Que los clientes llamen directo a Auth0:** el límite quedaría en el rate limit interno de Auth0, que no se
  publica, no se configura y no se puede testear.

## Consecuencias

- Todas las llamadas a Auth0 salen de la IP del servicio: un ataque distribuido podría agotar ese límite. Se
  acepta por el bajo volumen.
- Hay un endpoint público más, con su configuración en Kong.
- El tenant se configura a mano. El vencimiento de 1 hora requiere personalizar la plantilla de Auth0, y eso
  exige un proveedor de email propio.
- El usuario no vuelve solo a la web: el resultado lo muestran las pantallas de Auth0.
- El conteo y el alta no son atómicos: una ráfaga simultánea puede pasar el límite por poco; lo acota el límite
  por IP.
