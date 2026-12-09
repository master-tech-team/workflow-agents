# Checklist de seguridad por superficie (apply-fix, paso 5.1)

> Lee solo las secciones de las superficies que tocó el fix: localízalas con
> `grep -n '^## ' .ia/shared/fixes/security-checklist.md` y lee cada una con `sed -n '<inicio>,<fin>p'`.
> No leas el archivo completo.

## db — Base de datos (tablas, RLS, migraciones)
- Toda tabla nueva con RLS habilitado.
- INSERT/UPDATE con `WITH CHECK` que impida mover filas a otro tenant o cambiar columnas de privilegio
  (rol, estado, tenant, dueño, montos, saldos, estado de pago).
- Nada de `USING (true)` sobre datos sensibles.
- Sin GRANT a anon salvo necesidad justificada.
- Columnas nuevas de tablas con grants por columna incluidas donde corresponda.

## rpc — Funciones `SECURITY DEFINER` / RPCs
- `search_path` fijo.
- Autorización explícita dentro de la función contra el JWT (`auth.uid()`); nunca confiar en
  `p_user_id`/`p_community_id` del cliente.
- `REVOKE EXECUTE` de PUBLIC/anon y `GRANT` explícito solo a quien la usa.
- Sin SQL dinámico con valores concatenados (usar `format('%I', …)`/`USING`).

## backend — Endpoints / Edge Functions / workers
- Autenticación (verify_jwt o validación propia) y autorización sobre el recurso pedido (sin IDOR: si
  usa service role, verificar antes que el llamante tenga permiso sobre ese tenant/registro).
- Webhooks con firma verificada; secretos comparados en tiempo constante.
- Rate limit en endpoints públicos o que envían correos/SMS.
- Sin open redirect ni SSRF con URLs del request.
- Datos del usuario escapados en HTML de correos.
- Errores sin detalles internos; respuestas que no permitan enumerar usuarios.

## frontend — Frontend / apps
- Sin `innerHTML`/`bypassSecurityTrust*` con datos del usuario.
- Ningún secreto ni service role en el cliente.
- Los guards de UI no son la autorización: confirma que el backend (RLS/endpoint) también rechaza la acción.
- Tokens fuera de URLs persistentes y de logs.

## identidad — Autorización por identidad
- Nunca autorizar por dominio de correo, por `user_metadata` (lo controla el usuario) ni por campos
  editables por el propio usuario.

## ci — Secretos, dependencias y CI
- No commitear secretos ni imprimirlos en logs.
- Dependencias nuevas sin vulnerabilidades altas/críticas conocidas.
- Workflows sin inyección de `${{ github.event.* }}` en `run:`.

## despliegue — Despliegue
- Si se creó una función/endpoint nuevo, confirma que queda en la lista de despliegue y con la
  configuración de JWT correcta (una función que no se despliega con el código nuevo deja activa la
  versión vulnerable).
