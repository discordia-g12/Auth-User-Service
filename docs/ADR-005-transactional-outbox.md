# ADR-005: Transactional Outbox para eventos de dominio

- **Estado:** Aceptado
- **Fecha:** 27/09/2026

## Contexto

Los cambios de usuarios (alta, perfil, suspensión) se avisan a otros servicios por RabbitMQ. Escribir en la base
y publicar en el broker son dos operaciones independientes: si la segunda falla, o el proceso muere entre ambas,
el sistema queda inconsistente.

## Decisión

- El evento se guarda en `outbox_events` en la misma transacción que el cambio de dominio.
- Un worker aparte lee los pendientes en orden, los publica como mensajes persistentes y los marca procesados.
- La entrega es **al menos una vez**: los consumidores deduplican por `message_id`.
- Nombres de evento: `<agregado>.<hecho_en_pasado>`. El catálogo está en el [README](../README.md#eventos).

## Alternativas descartadas

- **Publicar directo en RabbitMQ al hacer el cambio:** es la doble escritura que describe el contexto.

## Consecuencias

- No hay eventos perdidos ni fantasmas.
- Hay que operar un proceso más y aceptar consistencia eventual.
- El worker no bloquea las filas que lee: con más de una instancia se duplicarían publicaciones.
- `user.registered` lleva el email, un dato personal: los consumidores no deben loguearlo ni guardarlo sin
  necesidad.
- Pendiente: versionado del esquema de los payloads.
