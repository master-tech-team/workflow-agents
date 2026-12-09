#!/usr/bin/env node
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const readline = require('readline');
const { execFileSync, spawnSync } = require('child_process');

// Rutas del paquete workflow-agents
const packageDir = __dirname;
const repoRoot = path.resolve(packageDir, '../..');
const promptsSourceDir = path.resolve(repoRoot, 'shared/prompts/fixes');
const templatesSourceDir = path.resolve(repoRoot, 'shared/templates/results');
const releasesFilePath = path.resolve(repoRoot, 'releases.json');
const defaultCentralRegistry = process.env.WORKFLOW_AGENTS_REGISTRY || path.join(repoRoot, '.workflow-agents-registry.json');
const localRegistryPath = path.join(os.homedir(), '.workflow-agents', 'installations.json');

// ── Utilidades de versión, git y registro ──────────────────────────────────

function parseSemver(v) {
  if (!v) return [0, 0, 0];
  const nums = String(v).match(/\d+/g) || [];
  return [Number(nums[0] || 0), Number(nums[1] || 0), Number(nums[2] || 0)];
}

function compareSemver(a, b) {
  const pa = parseSemver(a);
  const pb = parseSemver(b);
  for (let i = 0; i < 3; i++) {
    if (pa[i] !== pb[i]) return pa[i] - pb[i];
  }
  return 0;
}

function readJsonSafe(filePath, fallback = null) {
  try {
    if (!fs.existsSync(filePath)) return fallback;
    return JSON.parse(fs.readFileSync(filePath, 'utf-8'));
  } catch {
    return fallback;
  }
}

function writeJsonSafe(filePath, data, mode = null) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, JSON.stringify(data, null, 2) + '\n', 'utf-8');
  if (mode !== null) {
    try { fs.chmodSync(filePath, mode); } catch { /* Windows/no-op */ }
  }
}

function runGitSafe(args, cwd) {
  try {
    return execFileSync('git', args, { cwd, stdio: ['ignore', 'pipe', 'ignore'] }).toString('utf-8').trim();
  } catch {
    return '';
  }
}

function detectGitIdentity(cwd) {
  const name = runGitSafe(['config', 'user.name'], cwd) || os.userInfo().username || 'unknown';
  const email = runGitSafe(['config', 'user.email'], cwd) || '';
  return { name, email };
}

function normalizeRepoUrl(raw) {
  if (!raw) return '';
  const ssh = raw.match(/^git@github\.com:([^/]+\/[^/]+?)(?:\.git)?$/);
  if (ssh) return `https://github.com/${ssh[1]}`;
  return raw.replace(/\.git$/, '');
}

function loadReleasesCatalog() {
  const catalog = readJsonSafe(releasesFilePath, {
    package: 'workflow-agents/fixes',
    latest: '1.0.0',
    repository: '',
    releases: []
  });
  if (!catalog.repository) {
    catalog.repository = normalizeRepoUrl(runGitSafe(['remote', 'get-url', 'origin'], repoRoot));
  }
  return catalog;
}

function getReleasesBetween(catalog, fromVersion, toVersion) {
  const rels = (catalog.releases || []).filter(r =>
    compareSemver(r.version, fromVersion) > 0 && compareSemver(r.version, toVersion) <= 0
  );
  rels.sort((a, b) => compareSemver(b.version, a.version));
  return rels;
}

function printWhatsNew(fromVersion, toVersion, releases) {
  console.log('--------------------------------------------------');
  console.log(`Novedades: v${fromVersion} -> v${toVersion}`);
  console.log('--------------------------------------------------');
  releases.forEach(rel => {
    console.log(`\n• v${rel.version} (${rel.date || ''}) — ${rel.title || ''}`);
    (rel.highlights || []).forEach(h => console.log(`    - ${h}`));
    if (rel.migration_notes) {
      console.log(`    Nota de migración: ${rel.migration_notes}`);
    }
  });
  console.log('--------------------------------------------------\n');
}

function makeInstallId(email, telegramChatId, projectName, name) {
  const seed = `${(email || '').toLowerCase()}|${telegramChatId || ''}|${(projectName || '').toLowerCase()}|${(name || '').toLowerCase()}`;
  return crypto.createHash('sha256').update(seed).digest('hex').slice(0, 12);
}

function upsertRegistryEntry(registryPath, entry, restrictMode = false) {
  const data = readJsonSafe(registryPath, { schema_version: 1, updated_at: null, installations: [] });
  if (!Array.isArray(data.installations)) data.installations = [];

  const idx = data.installations.findIndex(item => {
    if (entry.project_path && item.project_path && item.project_path === entry.project_path) return true;
    if (item.id && entry.id && item.id === entry.id) return true;
    return false;
  });

  const now = new Date().toISOString().slice(0, 19);
  if (idx >= 0) {
    const prev = data.installations[idx];
    const merged = { ...prev };
    Object.entries(entry).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') merged[k] = v;
    });
    merged.installed_at = prev.installed_at || now;
    merged.updated_at = now;
    if (merged.notifications_enabled === undefined) merged.notifications_enabled = true;
    data.installations[idx] = merged;
  } else {
    data.installations.push({
      ...entry,
      installed_at: now,
      updated_at: now,
      notifications_enabled: true
    });
  }

  data.updated_at = now;
  writeJsonSafe(registryPath, data, restrictMode ? 0o600 : null);
}

async function postWebhookBestEffort(webhookUrl, payload) {
  if (!webhookUrl || !/^https?:\/\//i.test(webhookUrl)) return;
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    await fetch(webhookUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: controller.signal
    });
    clearTimeout(timer);
    console.log('[OK] Instalación reportada al webhook configurado.');
  } catch (err) {
    console.warn(`[WARN] No se pudo reportar al webhook (instalación local intacta): ${err.message}`);
  }
}

function askYesNo(question) {
  return new Promise(resolve => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl.question(question, answer => {
      rl.close();
      const norm = String(answer || '').trim().toLowerCase();
      resolve(norm === 's' || norm === 'si' || norm === 'sí' || norm === 'y' || norm === 'yes');
    });
  });
}

// ── Parseo de argumentos (100% compatible con positional [agentDir] [iaDir]) ──

function parseArgs(argv) {
  const opts = {
    positional: [],
    check: false,
    listInstalls: false,
    updateAll: false,
    yes: false,
    noRegister: false,
    registry: defaultCentralRegistry,
    webhook: process.env.WORKFLOW_AGENTS_REGISTRY_WEBHOOK || '',
    email: '',
    telegramChatId: ''
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--check') opts.check = true;
    else if (arg === '--list-installs') opts.listInstalls = true;
    else if (arg === '--update-all') opts.updateAll = true;
    else if (arg === '--yes' || arg === '-y') opts.yes = true;
    else if (arg === '--no-register') opts.noRegister = true;
    else if (arg === '--registry' && argv[i + 1]) opts.registry = path.resolve(argv[++i]);
    else if (arg === '--webhook' && argv[i + 1]) opts.webhook = argv[++i];
    else if (arg === '--email' && argv[i + 1]) opts.email = argv[++i];
    else if (arg === '--telegram-chat-id' && argv[i + 1]) opts.telegramChatId = argv[++i];
    else if (arg === '--help' || arg === '-h') {
      console.log(`Uso:
  node packages/fixes/install.js [agentDir] [iaDir] [opciones]

Opciones:
  --check                   Verifica si hay una versión más nueva para el proyecto actual sin modificar archivos
  --list-installs           Muestra el registro de proyectos/instaladores y su versión actual
  --update-all [--yes]      Revisa todos los proyectos instalados en esta máquina y ofrece actualizarlos
  --registry <ruta>         Ruta del registro central de instaladores (default: .workflow-agents-registry.json)
  --email <correo>          Registra/actualiza el correo del instalador para avisos de nuevas versiones
  --telegram-chat-id <id>   Registra el chat_id de Telegram del instalador para avisos de nuevas versiones
  --webhook <url>           Webhook HTTP opcional para reportar instalaciones a un servidor central
  --no-register             Omite el registro local y central de esta instalación`);
      process.exit(0);
    } else if (!arg.startsWith('-')) {
      opts.positional.push(arg);
    }
  }
  return opts;
}

// ── Modos especiales: --list-installs y --update-all ───────────────────────

function handleListInstalls(opts, catalog) {
  const latest = catalog.latest;
  console.log(`workflow-agents — última versión en este origen: v${latest}\n`);

  const sections = [
    { title: `Registro local de esta máquina (${localRegistryPath})`, file: localRegistryPath },
    { title: `Registro central de instaladores (${opts.registry})`, file: opts.registry }
  ];

  sections.forEach(sec => {
    const reg = readJsonSafe(sec.file, null);
    console.log(`== ${sec.title} ==`);
    if (!reg || !Array.isArray(reg.installations) || reg.installations.length === 0) {
      console.log('  (Sin registros)\n');
      return;
    }
    reg.installations.forEach(item => {
      const ver = item.installed_version || '0.0.0';
      const outdated = compareSemver(ver, latest) < 0;
      const badge = outdated ? `DESACTUALIZADO (v${ver} -> v${latest})` : `al día (v${ver})`;
      const who = item.name || item.email || 'desconocido';
      const where = item.project_path || item.project_name || '-';
      const contact = [item.email, item.telegram_chat_id ? `tg:${item.telegram_chat_id}` : ''].filter(Boolean).join(', ');
      console.log(`  - ${item.project_name || path.basename(where)} | ${who}${contact ? ` (${contact})` : ''} | ${badge}`);
      if (item.project_path) console.log(`      Ruta: ${item.project_path} [${item.agent_dir || '.agents'}, ${item.ia_dir || '.ia'}]`);
    });
    console.log('');
  });
}

async function handleUpdateAll(opts, catalog) {
  const latest = catalog.latest;
  const reg = readJsonSafe(localRegistryPath, null);
  if (!reg || !Array.isArray(reg.installations) || reg.installations.length === 0) {
    console.log(`No hay proyectos registrados en ${localRegistryPath}.`);
    return;
  }

  const outdated = reg.installations.filter(item =>
    item.project_path && fs.existsSync(item.project_path) && compareSemver(item.installed_version || '0.0.0', latest) < 0
  );

  if (outdated.length === 0) {
    console.log(`[OK] Todos los proyectos registrados en esta máquina están al día (v${latest}).`);
    return;
  }

  console.log(`Se encontraron ${outdated.length} proyecto(s) desactualizado(s) respecto a v${latest}:\n`);
  outdated.forEach((item, i) => {
    console.log(`  ${i + 1}. ${item.project_name} (${item.project_path}) — v${item.installed_version} -> v${latest}`);
  });

  const minVersion = outdated.reduce(
    (min, it) => (compareSemver(it.installed_version || '0.0.0', min) < 0 ? (it.installed_version || '0.0.0') : min),
    latest
  );
  const delta = getReleasesBetween(catalog, minVersion, latest);
  if (delta.length > 0) {
    console.log('');
    printWhatsNew(minVersion, latest, delta);
  }

  for (const item of outdated) {
    const proceed = opts.yes || await askYesNo(`¿Actualizar '${item.project_name}' (v${item.installed_version} -> v${latest})? [s/N]: `);
    if (!proceed) {
      console.log(`  [OMITIDO] ${item.project_name}`);
      continue;
    }
    const args = [__filename, item.agent_dir || '.agents', item.ia_dir || '.ia'];
    if (opts.noRegister) args.push('--no-register');
    if (opts.registry) args.push('--registry', opts.registry);
    const res = spawnSync(process.execPath, args, { cwd: item.project_path, stdio: 'inherit' });
    if (res.status !== 0) {
      console.error(`[ERROR] Falló la actualización en ${item.project_path}`);
    }
  }
}

// ── Instalación principal ──────────────────────────────────────────────────

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const catalog = loadReleasesCatalog();
  const currentVersion = catalog.latest || '1.0.0';

  if (opts.listInstalls) {
    handleListInstalls(opts, catalog);
    return;
  }

  if (opts.updateAll) {
    await handleUpdateAll(opts, catalog);
    return;
  }

  // Banner de bienvenida
  console.log('==================================================');
  console.log(`ASISTENTE DE INSTALACIÓN: SKILLS-FIXES (v${currentVersion})`);
  console.log('==================================================\n');

  const agentDirArg = opts.positional[0] || '.agents';
  const iaDirArg = opts.positional[1] || '.ia';

  // Los destinos relativos pertenecen al proyecto desde el que se invoca el comando.
  const projectRoot = process.cwd();
  const agentDir = path.resolve(projectRoot, agentDirArg);
  const iaDir = path.resolve(projectRoot, iaDirArg);

  // Revisar versión previa instalada en este proyecto
  const versionMetaPath = path.join(iaDir, 'shared', 'fixes', '.installed-version.json');
  const prevMeta = readJsonSafe(versionMetaPath, null);
  const prevVersion = prevMeta && prevMeta.version ? prevMeta.version : null;

  if (opts.check) {
    if (!prevVersion) {
      console.log(`Este proyecto aún no tiene registrada una versión instalada. Última disponible: v${currentVersion}.`);
      process.exit(10);
    }
    if (compareSemver(prevVersion, currentVersion) < 0) {
      console.log(`Hay una nueva versión disponible: v${currentVersion} (instalada: v${prevVersion}).\n`);
      const delta = getReleasesBetween(catalog, prevVersion, currentVersion);
      if (delta.length > 0) printWhatsNew(prevVersion, currentVersion, delta);
      console.log(`Ejecuta para actualizar:\n  node ${__filename} ${agentDirArg} ${iaDirArg}`);
      process.exit(10);
    }
    console.log(`[OK] Proyecto actualizado en v${prevVersion}.`);
    return;
  }

  if (prevVersion && compareSemver(prevVersion, currentVersion) < 0) {
    console.log(`Actualizando proyecto de v${prevVersion} -> v${currentVersion}...\n`);
    const delta = getReleasesBetween(catalog, prevVersion, currentVersion);
    if (delta.length > 0) printWhatsNew(prevVersion, currentVersion, delta);
  }

  console.log('Instalando archivos...');
  console.log(`Carpeta del agente: ${agentDir}`);
  console.log(`Carpeta de IA:      ${iaDir}\n`);

  // Asegurar directorios de destino
  const dirsToCreate = [
    path.join(iaDir, 'shared', 'fixes'),
    path.join(iaDir, 'shared', 'fixes', 'templates'),
    path.join(iaDir, 'shared', 'fixes', 'scripts'),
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
    path.join(agentDir, 'skills', 'check-updates'),
    path.join(agentDir, 'skills', 'config-telegram'),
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
    'apply-implementation-release-prompt.yaml',
    'security-checklist.md',
    'show-implementations-prompt.yaml',
    'check-updates-prompt.yaml',
    'config-telegram-prompt.yaml'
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

  // Copiar scripts ligeros de actualizaciones y puente Telegram
  ['check-updates.py', 'check-updates', 'telegram-bridge.py', 'telegram-bridge'].forEach(scriptName => {
    const src = path.join(repoRoot, scriptName);
    const dest = path.join(iaDir, 'shared', 'fixes', 'scripts', scriptName);
    if (fs.existsSync(src)) {
      fs.copyFileSync(src, dest);
      try { fs.chmodSync(dest, 0o755); } catch { /* Windows/no-op */ }
      console.log(`[OK] Copiado Script Auxiliar:  ${path.relative(projectRoot, dest)}`);
    }
  });

  // Helper para formatear rutas en markdown de manera segura
  function getMarkdownPath(absolutePath) {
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
      description: 'Planifica una funcionalidad completa como implementación con nombre corto (ej. renta-departamentos): genera vía generate-fix o adopta los fixes que la componen, los ordena por dependencias, registra pasos manuales y crea su manifiesto en .ia/results/implementations/<nombre>/. También corre en modo remoto desde Telegram (/new, remote-request:<ruta>) y fija el canal de control (remote|local)',
      promptFile: 'generate-implementation-prompt.yaml'
    },
    'apply-implementation': {
      name: 'apply-implementation',
      description: 'Comienza o continúa una implementación: crea o se cambia a su rama feature/<nombre>, aplica sus fixes en orden vía apply-fix con un commit por fix, se detiene en pasos manuales y al completar integra hacia la rama base y la de producción, sube y despliega previa confirmación. Modos: continue, one, release, release-batch (varias ready_to_release juntas en un solo despliegue), notify, redeploy (corrige y relanza un despliegue fallido tras integrar) y control-local (trae a la compu una implementación administrada desde Telegram). Respeta el canal de control: lo iniciado en Telegram se administra allí y lo local, en local, con las preguntas de la compu también en Telegram (gana la primera respuesta)',
      promptFile: 'apply-implementation-prompt.yaml'
    },
    'show-implementations': {
      name: 'show-implementations',
      description: 'Muestra las implementaciones en curso con su estado, canal de control (remoto/local), avance en fixes (ej. 5/10), rama, siguiente fix y bloqueos. Solo lectura',
      promptFile: 'show-implementations-prompt.yaml'
    },
    'check-updates': {
      name: 'check-updates',
      description: 'Verifica si hay una nueva versión de workflow-agents (Skills-Fixes), muestra qué hay de nuevo desde la versión instalada y pregunta si deseas actualizar',
      promptFile: 'check-updates-prompt.yaml'
    },
    'config-telegram': {
      name: 'config-telegram',
      description: 'Asistente guiado para configurar Telegram en el proyecto (bot token, chat_id, auto-escucha en segundo plano, creación remota con /new, fixes-config.yaml y mensaje de prueba)',
      promptFile: 'config-telegram-prompt.yaml'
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
    'show-implementations.md',
    'check-updates.md',
    'config-telegram.md'
  ];

  commands.forEach(cmd => {
    const src = path.resolve(repoRoot, 'commands', cmd);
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

Este índice describe las skills y comandos disponibles para el agente de IA en este proyecto y su orden recomendado de ejecución (versión instalada: \`v${currentVersion}\`).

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
- **[generate-implementation](skills/generate-implementation/SKILL.md)** (\`/generate-implementation\`): Planifica una funcionalidad completa con un nombre corto (ej. \`renta-departamentos\`), genera o adopta sus fixes en orden de dependencias y crea su manifiesto de control. Desde Telegram: \`/new <proyecto> <nombre> <descripción>\` (con \`allow_remote_create: true\`) la planifica en remoto y envía el plan con \`[▶ Iniciar implementación]\`.
- **[apply-implementation](skills/apply-implementation/SKILL.md)** (\`/apply-implementation\`): Comienza o continúa la implementación en su rama \`feature/<nombre>\` (la crea o se cambia a ella), aplica los fixes con un commit por fix y, al terminar, integra, sube y despliega a producción previa confirmación. Soporta alertas y decisiones vía Telegram (\`implementations.remote\`). Con \`redeploy\` corrige y relanza un despliegue fallido tras integrar (botón \`[🛠 Corregir y relanzar]\` en Telegram, tope \`max_redeploy_attempts\`). Canal de control por implementación (\`control: remote|local\`): \`/run\` y \`/take <proyecto> <nombre>\` en Telegram, \`control-local\` en la compu.
- **[show-implementations](skills/show-implementations/SKILL.md)** (\`/show-implementations\`): Muestra las implementaciones en curso y su avance (ej. 5/10).

### 5. Configuración remota y actualizaciones del paquete
- **[config-telegram](skills/config-telegram/SKILL.md)** (\`/config-telegram\`): Asistente guiado que solicita tus datos de Telegram, guarda las credenciales en \`.env.telegram\` (protegido en \`.gitignore\`), activa la escucha automática en segundo plano, permite activar la creación remota (\`allow_remote_create\`) y envía un mensaje de prueba. En Telegram, \`/help\` lista los comandos y sugiere las próximas ejecuciones.
- **[check-updates](skills/check-updates/SKILL.md)** (\`/check-updates\`): Verifica si existe una nueva versión de \`workflow-agents\`, muestra qué hay de nuevo desde la versión instalada y pregunta si deseas actualizar.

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
  console.log(`[OK] Copiado Índice de Ref:     ${path.relative(projectRoot, indexDest)}`);

  // Guardar metadatos de versión instalada en el proyecto destino
  const identity = detectGitIdentity(projectRoot);
  const effectiveEmail = opts.email || identity.email || '';
  const projectName = path.basename(projectRoot);
  const nowIso = new Date().toISOString().slice(0, 19);

  const versionMeta = {
    package: catalog.package || 'workflow-agents/fixes',
    version: currentVersion,
    installed_at: (prevMeta && prevMeta.installed_at) || nowIso,
    updated_at: nowIso,
    installed_by: {
      name: identity.name,
      email: effectiveEmail
    },
    project_name: projectName,
    project_path: projectRoot,
    agent_dir: agentDirArg,
    ia_dir: iaDirArg,
    source_dir: repoRoot,
    source_repo: catalog.repository || ''
  };
  writeJsonSafe(versionMetaPath, versionMeta);
  console.log(`[OK] Registrada Versión:       ${path.relative(projectRoot, versionMetaPath)} (v${currentVersion})`);

  // Registrar instalación en registro local (~/.workflow-agents/installations.json) y registro central
  if (!opts.noRegister) {
    const installRecord = {
      id: makeInstallId(effectiveEmail, opts.telegramChatId, projectName, identity.name),
      name: identity.name,
      email: effectiveEmail || null,
      telegram_chat_id: opts.telegramChatId || null,
      project_name: projectName,
      project_path: projectRoot,
      agent_dir: agentDirArg,
      ia_dir: iaDirArg,
      installed_version: currentVersion,
      source_dir: repoRoot,
      source_repo: catalog.repository || '',
      os: os.platform()
    };

    try {
      upsertRegistryEntry(localRegistryPath, installRecord, true);
      console.log(`[OK] Registro local actualizado:   ${localRegistryPath}`);
    } catch (err) {
      console.warn(`[WARN] No se pudo actualizar el registro local: ${err.message}`);
    }

    try {
      upsertRegistryEntry(opts.registry, installRecord, true);
      console.log(`[OK] Registro central actualizado: ${opts.registry}`);
    } catch (err) {
      console.warn(`[WARN] No se pudo actualizar el registro central: ${err.message}`);
    }

    if (opts.webhook) {
      await postWebhookBestEffort(opts.webhook, {
        event: prevVersion ? 'updated' : 'installed',
        previous_version: prevVersion,
        ...installRecord
      });
    }
  }

  console.log('\nInstalación estructurada completada con éxito.');
  console.log('Las herramientas (Cursor/Codex/Claude Code) y las skills de tu agente están sincronizadas.');
  console.log('==================================================');
}

main().catch(err => {
  console.error(`[ERROR] ${err.message}`);
  process.exit(1);
});
