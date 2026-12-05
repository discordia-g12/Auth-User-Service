# ADR-004: Pipeline de CI/CD

> **Marcado:** según la [guía](https://github.com/discordia-g12/discordia-orchestrator/blob/develop/docs/GUIA-DOCUMENTACION.md)
> no es una decisión de diseño. Se conserva hasta que el equipo resuelva si se borra.

- **Estado:** Aceptado
- **Fecha:** 27/09/2026

## Contexto

La consigna exige CI en cada push que bloquee el merge ante fallas, cobertura mínima de 85 % en el backend y CD
documentado; además recomienda análisis estático de seguridad.

## Decisión

- GitHub Actions: ruff, bandit, migraciones contra un Postgres del job y pytest con cobertura mínima de 85 %.
- La configuración vive en `pyproject.toml`, igual en local y en CI.
- Los tests corren sobre SQLite en memoria; el Postgres del job solo valida las migraciones.
- La imagen se publica en GHCR en cada push, y desde `main` se despliega con el workflow del orquestador (el CD
  se agregó el 26/10/2026; la versión original lo dejaba fuera de alcance).

## Alternativas descartadas

- **Tests sobre Postgres:** SQLite da más velocidad y una base nueva por test sin estado compartido.

## Consecuencias

- SQLite puede ocultar diferencias con Postgres (constraints, mensajes de error, tipos, zonas horarias).
- El Postgres del CI (16) no es la versión mayor que usa el compose del orquestador (18).
