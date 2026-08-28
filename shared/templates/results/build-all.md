# Reglas y Estructura para el Archivo `build-all.js`

Este documento define la estructura técnica del archivo genérico de compilación y despliegue `.ia/results/scripts/build-all.js`, cómo debe crearse si no existe, y las reglas que debe seguir el agente para registrar nuevos elementos.

---

## 1. Contenido Requerido y Estructura del Archivo

El archivo `.ia/results/scripts/build-all.js` es un script ejecutable de **Node.js** que consolida y automatiza la compilación de aplicaciones frontend (típicamente Angular) y el despliegue de Edge Functions de Supabase + Hosting de Firebase.

Debe contener los siguientes bloques estructurales principales:

### A. Encabezado e Importaciones
Debe inicializarse con el shebang de Node y el modo estricto, junto a los módulos nativos necesarios:
```javascript
#!/usr/bin/env node
'use strict';

const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const readline = require('readline');
```

### B. Definición de Constantes de Directorios
Debe definir las rutas relativas al proyecto para que sea portable:
```javascript
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SHARED_SUPABASE_DIR = path.join(REPO_ROOT, 'source', 'frontend', 'shared', 'supabase');
const SUPABASE_DIR = path.join(REPO_ROOT, 'supabase');
const LOGS_DIR = path.join(__dirname, 'logs');
const SUPABASE_PROJECT_REF = process.env.SUPABASE_PROJECT_REF || 'saocwgwwqxzohujwftbs';
```

### C. Registro de Proyectos Frontend (`PROJECTS` y `PROJECT_ORDER`)
Un diccionario `PROJECTS` que contenga metadatos de cada frontend, y un arreglo `PROJECT_ORDER` que especifique el orden de compilación secuencial.

```javascript
const PROJECTS = {
  onboarding: {
    key: 'onboarding',
    label: 'onboarding',
    dir: path.join(REPO_ROOT, 'source', 'frontend', 'onboarding'),
    needsShared: true,
    url: 'http://localhost:4200 (desarrollo) / https://onboarding.chandify.com (producción)',
  },
  // Nuevos frontends se añaden aquí
};

const PROJECT_ORDER = ['onboarding'];
```

### D. Registro de Edge Functions (`EDGE_FUNCTIONS`)
Un arreglo que contenga las funciones de Supabase con sus flags especiales de despliegue (por ejemplo, omitir la verificación de JWT si aplica):

```javascript
const EDGE_FUNCTIONS = [
  { name: 'create-tenant-with-owner' },
  { name: 'check-user-confirmation-status', extraArgs: ['--no-verify-jwt'] },
  // Nuevas Edge Functions se añaden aquí
];
```

---

## 2. Reglas de Modificación para el Agente (`apply-fix`)

Cuando el agente aplique un fix y cree nuevos elementos que requieran ser desplegados:

### A. Si se añade un nuevo Frontend / Aplicación
1. Agregar una entrada en el objeto `PROJECTS` siguiendo el formato existente:
   ```javascript
   nombre_proyecto: {
     key: 'nombre_proyecto',
     label: 'etiqueta-visible',
     dir: path.join(REPO_ROOT, 'ruta', 'al', 'proyecto'),
     needsShared: false, // o true si usa librerías compartidas
     url: 'https://url-del-proyecto.com',
   }
   ```
2. Agregar la clave del proyecto al arreglo `PROJECT_ORDER` en el orden secuencial correspondiente.

### B. Si se añade una nueva Edge Function de Supabase
1. Localizar el arreglo `EDGE_FUNCTIONS`.
2. Insertar un nuevo objeto al final o en la sección adecuada:
   - Si requiere verificación JWT (por defecto): `{ name: 'nombre-de-la-funcion' }`
   - Si no requiere verificación JWT (declarado en `config.toml` con `verify_jwt = false`): `{ name: 'nombre-de-la-funcion', extraArgs: ['--no-verify-jwt'] }`

---

## 3. Plantilla Base (Boilerplate) si el archivo NO existe

Si el archivo `.ia/results/scripts/build-all.js` no existe, el agente debe crearlo con la siguiente plantilla mínima funcional para asegurar la compatibilidad:

```javascript
#!/usr/bin/env node
'use strict';

const { spawn, spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SUPABASE_DIR = path.join(REPO_ROOT, 'supabase');
const SUPABASE_PROJECT_REF = process.env.SUPABASE_PROJECT_REF || '';

// Proyectos Frontend Angular/Vite registrados para compilación
const PROJECTS = {
  // Se agregan dinámicamente con cada fix
};

const PROJECT_ORDER = [];

// Edge Functions de Supabase registradas para despliegue
const EDGE_FUNCTIONS = [
  // Se agregan dinámicamente con cada fix
];

async function main() {
  console.log("Iniciando build-all.js genérico...");
  // Lógica básica de iteración y ejecución de comandos de build/deploy
}

main();
```
