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
  path.join(agentDir, 'skills', 'generate-fix'),
  path.join(agentDir, 'skills', 'apply-fix'),
  path.join(agentDir, 'skills', 'import-context'),
  path.join(agentDir, 'skills', 'test-cases'),
  path.join(agentDir, 'skills', 'import-prototype'),
  path.join(agentDir, 'commands')
];

dirsToCreate.forEach(dir => {
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
});

// Copiar prompts base
const prompts = [
  'generate-fix-prompt.yaml',
  'apply-fix-prompt.yaml',
  'import-context-prompt.yaml',
  'test-cases-prompt.yaml',
  'import-prototype-prompt.yaml'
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
  'casos-uso-testers.md'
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
  'generate-fix.md',
  'apply-fix.md',
  'import-context.md',
  'test-cases.md',
  'import-prototype.md'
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
const indexContent = `# Índice de Skills de Fixes Técnicos

Este índice describe las skills de fixes disponibles para el agente de IA en este proyecto y su orden de uso sugerido.

## Relación de Skills

- **[import-prototype](skills/import-prototype/SKILL.md)**: Distribuye prototipos entre web, desktop y móvil, reutilizando cada app sin sobreingeniería ni cambios a la capa Tauri.

1. **[generate-fix](skills/generate-fix/SKILL.md)**: Analiza el problema, identifica o crea el scope del código, y genera un borrador de fix en YAML bajo la carpeta del scope en estado \`pending\`.
2. **[apply-fix](skills/apply-fix/SKILL.md)**: Lee un fix por clave/hash, aplica los cambios de código, ejecuta las pruebas de validación, y si todo sale bien, lo mueve a \`implemented\` y registra la ejecución.
3. **[import-context](skills/import-context/SKILL.md)**: Importa y migra fixes legados de otra carpeta al nuevo formato de forma inteligente.
4. **[test-cases](skills/test-cases/SKILL.md)**: Identifica un proyecto por su nombre, escanea su código fuente y genera/extrae los casos de uso para los testers en Markdown.

---

## Estructura de Carpetas

- **Configuración y Prompts Compartidos**: \`${path.relative(projectRoot, path.join(iaDir, 'shared', 'fixes'))}\`
- **Plantillas Autocontenidas**: \`${path.relative(projectRoot, path.join(iaDir, 'shared', 'fixes', 'templates'))}\`
- **Resultados de Fixes**: \`${path.relative(projectRoot, path.join(iaDir, 'results', 'fixes'))}\`
- **Resultados de Casos de Uso**: \`${path.relative(projectRoot, path.join(iaDir, 'results', 'tests'))}\`
`;

fs.writeFileSync(indexDest, indexContent, 'utf-8');
console.log(`[OK] Copiado Índice de Ref:     ${path.relative(projectRoot, indexDest)}\n`);

console.log('Instalación estructurada completada con éxito.');
console.log('Las herramientas (Cursor/Codex/Claude Code) y las skills de tu agente están sincronizadas.');
console.log('==================================================');
