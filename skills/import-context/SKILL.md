---
name: import-context
description: "Importa un directorio de fixes de una versión pasada convirtiéndolos al nuevo formato de manera inteligente usando tus capacidades de LLM."
---

# Importar Contexto de Fixes

Este comando escanea un directorio con fixes antiguos, analiza y migra su información de manera inteligente al nuevo formato hash-fecha-slug, los clasifica en las carpetas de estado (`pending/` o `implemented/`), los indexa en `00-index.yaml` y genera un reporte detallado en `import-report-*.yaml`.

## Ejecución

Cuando el usuario escribe `/import-context <ruta_directorio>`:

1. **Escanear Origen**: Lista todos los archivos `.md`, `.yaml` y `.yml` en la ruta recibida (`$ARGUMENTS`).
2. **Procesar cada Fix**:
   - Lee el contenido completo de cada archivo legacy.
   - **Extraer Información**: Analiza el archivo y extrae todos los campos detallados:
     - `title`: El título real del fix.
     - `project`: El proyecto o componente afectado (por ejemplo, `booking-flow`, `onboarding`, `admin-tenant`, etc. Mapea a las carpetas válidas configuradas en `fixes-config.yaml`).
     - `status`: Si el estado era "implementado", "resuelto" o "archived", cámbialo a `implemented`. Si era "pendiente" o "pending", cámbialo a `pending`.
     - `problem`:
       - `description`: La descripción completa del problema original (por ejemplo, el texto reproducible del bug).
       - `symptoms`: Lista de síntomas observables extraídos del archivo.
       - `expected_behavior`: Cómo debería comportarse el sistema según el objetivo del fix.
     - `resolved_question`:
       - `question`: "¿Qué resolvimos en este fix?"
       - `answer`: Explicación clara de la solución o cambios realizados.
     - `context`:
       - `summary`: Resumen del contexto técnico o regla de negocio.
       - `legacy_references`: Registro del ID legacy y ruta original.
     - `scope`:
       - `affected_paths`: Lista de archivos que se modificaron o permitieron modificar.
       - `allowed_changes`: Lista de cambios permitidos.
       - `out_of_scope`: Limitaciones o archivos que no debían tocarse.
     - `root_cause_analysis`:
       - `suspected_causes`: Causas sospechosas analizadas.
       - `files_to_inspect_first`: Archivos a inspeccionar primero.
     - `implementation`:
       - `strategy`: Estrategia técnica.
       - `steps`: Lista con todos los pasos detallados de la implementación (NO uses referencias vacías como "Ver archivo original").
       - `refactor_notes`: Notas de refactorización si aplican.
     - `security`:
       - `considerations`: Consideraciones de seguridad.
       - `forbidden`: Prácticas prohibidas.
     - `quality`:
       - `best_practices`: Buenas prácticas.
     - `validation`:
       - `commands`: Comandos para validar el build/tests.
       - `manual_checks`: Pruebas manuales sugeridas.
       - `acceptance_criteria`: Criterios de aceptación detallados.
     - `rollback`:
       - `plan`: Plan de rollback si aplica.
     - `implementation_record`:
       - `implemented_at`: Fecha y hora de implementación si el estado es `implemented`.
       - `implemented_by`: `import-context`
       - `notes`: Notas detalladas extraídas de la bitácora o bitácora de cambios.
3. **Guardar Fixes**:
   - Genera un hash único de 8 caracteres hexadecimales para el fix.
   - Construye el nuevo ID: `FX-YYYYMMDD-HHmm-hash8-slug` (usando la fecha/hora actual, el hash y el slug del título).
   - Guarda el nuevo archivo YAML estructurado en la ruta: `prompts/ai/fixes/<proyecto>/<estado>/FX-YYYYMMDD-HHmm-hash8-slug.yaml` (donde `<estado>` es `pending` para pendientes y `implemented` para resueltos/archived).
4. **Actualizar Índice**:
   - Registra el fix importado en `prompts/ai/fixes/00-index.yaml` bajo la lista de `fixes`.
5. **Generar Reporte**:
   - Crea un reporte de importación detallado en YAML `import-report-YYYYMMDD-hash.yaml` en `prompts/ai/fixes/` que resuma los archivos detectados, importados y omitidos.
6. **Limpieza**:
   - Una vez finalizada la importación y verificado que los nuevos archivos YAML y el índice se escribieron correctamente, **elimina la carpeta de origen** (`$ARGUMENTS`) para evitar duplicados en futuras pasadas.
7. **Responder al Usuario**:
   - Muestra un resumen de los fixes importados y reportados con éxito, confirmando que la información de contexto está completamente integrada en el YAML.
