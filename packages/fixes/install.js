#!/usr/bin/env node
const fs = require('fs');
const path = require('path');

// Mostrar banner de bienvenida
console.log('==================================================');
console.log('ASISTENTE DE INSTALACIÓN: SKILLS-FIXES');
console.log('==================================================\n');

// Parsear argumentos
const agentDirArg = process.argv[2] || '.agents';
const iaDirArg = process.argv[3] || '.ia';

// Los destinos relativos pertenecen al proyecto desde el que se invoca el comando.
const projectRoot = process.cwd();
const agentDir = path.resolve(projectRoot, agentDirArg);
const iaDir = path.resolve(projectRoot, iaDirArg);

// Rutas de origen relativas al script
const packageDir = __dirname;
const promptsSourceDir = path.resolve(packageDir, '../../shared/prompts/fixes');
const templatesSourceDir = path.resolve(packageDir, '../../shared/templates/results');

console.log('Instalando archivos...');
console.log(`Carpeta del agente: ${agentDir}`);
console.log(`Carpeta de IA:      ${iaDir}\n`);

// Asegurar directorios de destino
const dirsToCreate = [
  path.join(iaDir, 'shared', 'fixes'),
  path.join(iaDir, 'shared', 'fixes', 'templates'),
  path.join(iaDir, 'results', 'fixes'),
  path.join(iaDir, 'results', 'tests'),
  path.join(iaDir, 'results', 'implementations'),
  path.join(iaDir, 'mvp', 'tasks', 'pendientes'),
  path.join(iaDir, 'mvp', 'tasks', 'aplicadas'),
  path.join(agentDir, 'skills', 'planning'),
  path.join(agentDir, 'skills', 'apply-planning-task'),
  path.join(agentDir, 'skills', 'generate-fix'),
  path.join(agentDir, 'skills', 'apply-fix'),
  path.join(agentDir, 'skills', 'import-context'),
  path.join(agentDir, 'skills', 'test-cases'),
  path.join(agentDir, 'skills', 'import-prototype'),
  path.join(agentDir, 'skills', 'generate-implementation'),
  path.join(agentDir, 'skills', 'apply-implementation'),
  path.join(agentDir, 'skills', 'show-implementations'),
  path.join(agentDir, 'commands')
];

dirsToCreate.forEach(dir => {
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
});

// Copiar prompts base
const prompts = [
  'planning-prompt.yaml',
  'apply-planning-task-prompt.yaml',
  'generate-fix-prompt.yaml',
  'apply-fix-prompt.yaml',
  'import-context-prompt.yaml',
  'test-cases-prompt.yaml',
  'import-prototype-prompt.yaml',
  'generate-implementation-prompt.yaml',
  'apply-implementation-prompt.yaml',
  'show-implementations-prompt.yaml'
];

prompts.forEach(prompt => {
  const src = path.join(promptsSourceDir, prompt);
  const dest = path.join(iaDir, 'shared', 'fixes', prompt);
  if (fs.existsSync(src)) {
    fs.copyFileSync(src, dest);
    console.log(`[OK] Creado Prompt Compartido: ${path.relative(projectRoot, dest)}`);
  } else {
    console.error(`[Error] No se encontró prompt de origen: ${src}`);
  }
});

// Copiar templates autocontenidos
const templates = [
  'ejecuciones.md',
  'ejecuciones.yaml',
  'impacto-documentacion-funcional.md',
  'impacto-documentacion-funcional.yaml',
  'casos-uso-testers.md',
  'mvp-task-template.yaml',
  '00-indice-mvp.md',
  'ejecuciones-mvp.md',
  'implementation-template.yaml',
  '00-implementaciones.md',
  'casos-uso-implementacion.md',
  'context-pack.md'
];

templates.forEach(template => {
  const src = path.join(templatesSourceDir, template);
  const dest = path.join(iaDir, 'shared', 'fixes', 'templates', template);
  if (fs.existsSync(src)) {
    fs.copyFileSync(src, dest);
    console.log(`[OK] Copiada Plantilla:        ${path.relative(projectRoot, dest)}`);
  } else {
    console.error(`[Error] No se encontró plantilla de origen: ${src}`);
  }
});

// Helper para formatear rutas en markdown de manera segura
function getMarkdownPath(absolutePath) {
  // Asegura que las barras diagonales sean correctas y codifica espacios si los hay
  let formatted = absolutePath.replace(/\\/g, '/');
  if (!formatted.startsWith('/')) {
    formatted = '/' + formatted;
  }
  return `file://${formatted}`;
}

// Crear adaptadores de skill
const skillDefinitions = {
  'planning': {
    name: 'planning',
    description: 'Lee la documentación del proyecto y, como equipo completo de ingeniería de desarrollo, genera las tareas ordenadas y estandarizadas del MVP bajo .ia/mvp/tasks/pendientes/ e indexa en 00-indice.md',
    promptFile: 'planning-prompt.yaml'
  },
  'apply-planning-task': {
    name: 'apply-planning-task',
    description: 'Detecta automáticamente la siguiente tarea pendiente del MVP en orden de ejecución (o la tarea especificada), codifica la solución, crea pruebas unitarias, ejecuta validaciones y solicita la revisión y confirmación del desarrollador antes de marcarla como aplicada.',
    promptFile: 'apply-planning-task-prompt.yaml'
  },
  'import-prototype': {
    name: 'import-prototype',
    description: 'Implementa prototipos fieles en web React, desktop React con Tauri y móvil React Native, ubicando cada pantalla en su app y reutilizando lo existente. No modifica la capa Tauri.',
    promptFile: 'import-prototype-prompt.yaml'
  },
  'generate-fix': {
    name: 'generate-fix',
    description: 'Analiza un bug/refactor, identifica el scope/proyecto, crea el borrador del fix (formato original YAML) bajo .ia/results/fixes/<proyecto>/pending/ e indexa en 00-indice.md',
    promptFile: 'generate-fix-prompt.yaml'
  },
  'apply-fix': {
    name: 'apply-fix',
    description: 'Busca un fix por clave/hash, lee el brief del fix, codifica los cambios respetando can_modify/cannot_modify, valida, mueve el YAML a implemented/, registra metadatos de ejecución e indexa',
    promptFile: 'apply-fix-prompt.yaml'
  },
  'import-context': {
    name: 'import-context',
    description: 'Escanea un directorio legacy de fixes, los migra al nuevo formato hash-fecha-slug, los copia a la estructura de resultados, actualiza el índice y realiza la limpieza',
    promptFile: 'import-context-prompt.yaml'
  },
  'test-cases': {
    name: 'test-cases',
    description: 'Identifica un proyecto/módulo del espacio de trabajo por su nombre, escanea su código fuente y genera/extrae los casos de uso principales y de borde para que los testers los validen',
    promptFile: 'test-cases-prompt.yaml'
  },
  'generate-implementation': {
    name: 'generate-implementation',
    description: 'Planifica una funcionalidad completa como implementación con nombre corto (ej. renta-departamentos): genera vía generate-fix o adopta los fixes que la componen, los ordena por dependencias, registra pasos manuales y crea su manifiesto en .ia/results/implementations/<nombre>/',
    promptFile: 'generate-implementation-prompt.yaml'
  },
  'apply-implementation': {
    name: 'apply-implementation',
    description: 'Comienza o continúa una implementación: crea o se cambia a su rama feature/<nombre>, aplica sus fixes en orden vía apply-fix con un commit por fix, se detiene en pasos manuales y al completar integra hacia la rama base y la de producción, sube y despliega previa confirmación',
    promptFile: 'apply-implementation-prompt.yaml'
  },
  'show-implementations': {
    name: 'show-implementations',
    description: 'Muestra las implementaciones en curso con su estado, avance en fixes (ej. 5/10), rama, siguiente fix y bloqueos. Solo lectura',
    promptFile: 'show-implementations-prompt.yaml'
  }
};

Object.entries(skillDefinitions).forEach(([key, value]) => {
  const skillMdDest = path.join(agentDir, 'skills', key, 'SKILL.md');
  const sharedPromptPath = path.join(iaDir, 'shared', 'fixes', value.promptFile);
  const clickableUrl = getMarkdownPath(sharedPromptPath);

  const content = `---
name: ${value.name}
description: "${value.description}"
---

# ${value.name.split('-').map(w => w.charAt(0).toUpperCase() + w.slice(1)).join(' ')}

Esta skill está configurada para ejecutarse a través de un prompt compartido centralizado en el proyecto.

Para ejecutar esta skill, debes leer y seguir estrictamente las instrucciones detalladas del prompt en formato YAML en la siguiente ruta:
[${value.promptFile}](${clickableUrl})

## Instrucciones de Ejecución
1. Lee las especificaciones del archivo YAML del prompt compartido para entender los parámetros de entrada requeridos.
2. Ejecuta los pasos indicados en las instrucciones del prompt.
3. Guarda el resultado en el directorio de resultados correspondientes.
`;

  fs.writeFileSync(skillMdDest, content, 'utf-8');
  console.log(`[OK] Creado Adaptador Skill:   ${path.relative(projectRoot, skillMdDest)}`);
});

// Copiar comandos de Claude Code si existen en la raíz del paquete
const commands = [
  'planning.md',
  'apply-planning-task.md',
  'generate-fix.md',
  'apply-fix.md',
  'import-context.md',
  'test-cases.md',
  'import-prototype.md',
  'generate-implementation.md',
  'apply-implementation.md',
  'show-implementations.md'
];

commands.forEach(cmd => {
  const src = path.resolve(packageDir, '../../commands', cmd);
  const dest = path.join(agentDir, 'commands', cmd);
  if (fs.existsSync(src)) {
    let content = fs.readFileSync(src, 'utf-8');
    
    // Reemplazar la URL absoluta file:/// primero
    const absolutePromptDir = path.resolve(iaDir, 'shared', 'fixes');
    const absoluteMarkdownUrl = getMarkdownPath(absolutePromptDir);
    content = content.replace(/file:\/\/\/\.ia\/shared\/fixes\//g, `${absoluteMarkdownUrl}/`);
    
    // Luego reemplazar el texto de ruta relativa
    const relativePromptDir = path.relative(projectRoot, path.join(iaDir, 'shared', 'fixes'));
    content = content.replace(/\.ia\/shared\/fixes\//g, `${relativePromptDir}/`);
    
    fs.writeFileSync(dest, content, 'utf-8');
    console.log(`[OK] Creado Comando Agente:    ${path.relative(projectRoot, dest)}`);
  }
});

// Crear índice general del agente
const indexDest = path.join(agentDir, '00-index.md');
const indexContent = `# Índice de Skills y Flujo de Trabajo de Agentes

Este índice describe las skills y comandos disponibles para el agente de IA en este proyecto y su orden recomendado de ejecución.

## Ciclo de Construcción y Mantenimiento

### 1. Fase Inicial: Planificación y Construcción del MVP
- **[planning](skills/planning/SKILL.md)** (\`/planning\`): Uno de los primeros comandos a ejecutar en un proyecto nuevo. Lee la documentación existente y, actuando como un equipo completo de ingeniería (Arquitectura, Backend, Frontend, QA, DevOps), genera las tareas ordenadas del MVP en \`.ia/mvp/tasks/pendientes/\`.
- **[apply-planning-task](skills/apply-planning-task/SKILL.md)** (\`/apply-planning-task\`): Selecciona automáticamente la siguiente tarea en orden estricto de ejecución, programa el código, crea pruebas unitarias, ejecuta validaciones y se detiene para que el desarrollador revise el código y confirme los cambios antes de moverla a \`.ia/mvp/tasks/aplicadas/\`.

### 2. Fase de Integración de Prototipos y Contexto
- **[import-prototype](skills/import-prototype/SKILL.md)** (\`/import-prototype\`): Distribuye prototipos entre web, desktop y móvil, reutilizando cada app sin sobreingeniería ni cambios a la capa Tauri.
- **[import-context](skills/import-context/SKILL.md)** (\`/import-context\`): Importa y migra fixes legados de otra carpeta al nuevo formato de forma inteligente.

### 3. Fase de Mantenimiento y Fixes Técnicos (Aprovecha el Contexto del MVP)
- **[generate-fix](skills/generate-fix/SKILL.md)** (\`/generate-fix\`): Analiza un bug o refactor aprovechando el contexto generado en las tareas del MVP, crea el borrador en YAML bajo \`.ia/results/fixes/<proyecto>/pending/\` e indexa en \`00-indice.md\`.
- **[apply-fix](skills/apply-fix/SKILL.md)** (\`/apply-fix\`): Aplica los cambios de código, ejecuta pruebas unitarias y validaciones, y tras el éxito, mueve el fix a \`implemented/\`.
- **[test-cases](skills/test-cases/SKILL.md)** (\`/test-cases\`): Identifica un proyecto por su nombre, escanea su código fuente y genera/extrae casos de uso para los testers en Markdown.

### 4. Implementaciones (funcionalidades de varios fixes)
- **[generate-implementation](skills/generate-implementation/SKILL.md)** (\`/generate-implementation\`): Planifica una funcionalidad completa con un nombre corto (ej. \`renta-departamentos\`), genera o adopta sus fixes en orden de dependencias y crea su manifiesto de control.
- **[apply-implementation](skills/apply-implementation/SKILL.md)** (\`/apply-implementation\`): Comienza o continúa la implementación en su rama \`feature/<nombre>\` (la crea o se cambia a ella), aplica los fixes con un commit por fix y, al terminar, integra, sube y despliega a producción previa confirmación.
- **[show-implementations](skills/show-implementations/SKILL.md)** (\`/show-implementations\`): Muestra las implementaciones en curso y su avance (ej. 5/10).

---

## Estructura de Carpetas

- **Tareas MVP (Pendientes y Aplicadas)**: \`${path.relative(projectRoot, path.join(iaDir, 'mvp', 'tasks'))}\`
- **Configuración y Prompts Compartidos**: \`${path.relative(projectRoot, path.join(iaDir, 'shared', 'fixes'))}\`
- **Plantillas Autocontenidas**: \`${path.relative(projectRoot, path.join(iaDir, 'shared', 'fixes', 'templates'))}\`
- **Resultados de Fixes**: \`${path.relative(projectRoot, path.join(iaDir, 'results', 'fixes'))}\`
- **Resultados de Casos de Uso**: \`${path.relative(projectRoot, path.join(iaDir, 'results', 'tests'))}\`
- **Implementaciones**: \`${path.relative(projectRoot, path.join(iaDir, 'results', 'implementations'))}\`
`;

fs.writeFileSync(indexDest, indexContent, 'utf-8');
console.log(`[OK] Copiado Índice de Ref:     ${path.relative(projectRoot, indexDest)}\n`);

console.log('Instalación estructurada completada con éxito.');
console.log('Las herramientas (Cursor/Codex/Claude Code) y las skills de tu agente están sincronizadas.');
console.log('==================================================');
