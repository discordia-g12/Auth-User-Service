# ADR-003: Imágenes en Amazon S3, subidas a través del servicio

- **Estado:** Aceptado
- **Fecha:** 27/09/2026 (revisado el 24/10/2026)

## Contexto

Los avatares y los íconos de servidor son públicos. La consigna prohíbe persistir binarios en bases de datos o
en el filesystem de los servidores. La decisión alcanza a Auth-User y a Server-Roles.

## Decisión

- **Un bucket S3** para todas las imágenes, con un prefijo por tipo y lectura pública solo en esos prefijos.
- **Un usuario IAM por servicio**, con permiso solo sobre su prefijo y claves por variables de entorno.
- **Subida a través del servicio** (`multipart/form-data`): valida el contenido real con Pillow (JPEG, PNG o
  WebP, hasta 5 MB y 4096×4096), recorta y guarda como WebP de 256×256, sin metadatos.
- **Clave única por subida**, cacheable para siempre. La imagen anterior se borra después de confirmar el
  cambio en la base.
- La base guarda solo la URL pública; el cambio de avatar se avisa con `user.profile.updated`.
- Sin S3 disponible, la operación responde `503` y no cambia nada.

## Alternativas descartadas

- **Cloudinary** (primera implementación): sumaba un segundo proveedor; el resto de la infraestructura está en
  AWS y comparte permisos, Terraform y presupuesto.
- **Rol IAM de la instancia:** ata el servicio a la EC2 donde corre y comparte permisos con todo lo que corra
  ahí.
- **Subida directa con *presigned POST*:** S3 no valida el contenido ni normaliza, y exige un paso de
  confirmación. Queda como mejora futura.
- **Binarios en PostgreSQL o en disco:** prohibido por la consigna.

## Consecuencias

- Cada subida ocupa memoria del servicio mientras se procesa.
- El módulo de storage está duplicado en Auth-User y Server-Roles: no hay librería compartida.
- Las URLs apuntan al bucket; `S3_PUBLIC_BASE_URL` permite cambiar el dominio sin tocar código.
- Los consumidores del evento tienen consistencia eventual.
- Pendiente: el `avatar_url` que se manda en el alta no restringe el dominio.
