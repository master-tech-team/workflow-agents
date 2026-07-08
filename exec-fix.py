#!/usr/bin/env python3
import os
import sys
import yaml
import argparse
import asyncio
import re
import unicodedata
from datetime import date
from pathlib import Path
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()


def load_config():
    """Carga la configuración desde fixes-config.yaml."""
    default_config = {
        "fixes_dir": "fixes",
        "projects": []
    }
    current = Path.cwd()
    config_paths = [
        current / "fixes-config.yaml",
        current / "tools" / "fixes-agent" / "fixes-config.yaml"
    ]
    for path in config_paths:
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    config = yaml.safe_load(f)
                    if config:
                        return {**default_config, **config}
            except Exception as e:
                print(f"Advertencia: Error al leer configuración en {path}: {e}")
    return default_config


FIX_EXTENSIONS = [".yaml", ".yml", ".md"]


def find_fix_file(fixes_dir, fix_key):
    """Busca el archivo de fix que coincida con la clave proporcionada.
    Soporta tanto fixes YAML (formato workflow-agents) como fixes Markdown
    legados (formato nativo de source/prompts/claude-code/fixes)."""
    fixes_path = Path(fixes_dir)

    direct_path = Path(fix_key)
    if direct_path.exists() and direct_path.suffix in FIX_EXTENSIONS:
        return direct_path

    direct_fixes_path = fixes_path / fix_key
    if direct_fixes_path.exists() and direct_fixes_path.suffix in FIX_EXTENSIONS:
        return direct_fixes_path

    search_patterns = []
    for ext in FIX_EXTENSIONS:
        search_patterns += [
            f"{fix_key}{ext}",
            f"{fix_key}-*{ext}",
            f"*-{fix_key}-*{ext}",
            f"*{fix_key}*{ext}",
        ]

    for pattern in search_patterns:
        matches = list(fixes_path.glob(f"**/{pattern}"))
        if matches:
            matches.sort(key=lambda p: len(p.name))
            return matches[0]

    return None


def _normalize_heading(text):
    """Quita acentos/puntuación y pasa a minúsculas para comparar encabezados
    Markdown de forma tolerante (los fixes legados no usan una nomenclatura
    consistente de encabezados)."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def _split_md_sections(content):
    """Divide un fix Markdown en (preámbulo, {heading_normalizado: contenido})."""
    parts = re.split(r"(?m)^##\s+(.+?)\s*$", content)
    preamble = parts[0]
    sections = {}
    for i in range(1, len(parts), 2):
        heading = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ""
        sections[_normalize_heading(heading)] = body.strip()
    return preamble, sections


def _extract_file_bullets(section_text):
    return re.findall(r"`([^`]+)`", section_text or "")


def _extract_fenced_or_raw(text):
    """Extrae el contenido de un bloque de código markdown. Los prompts de fix
    suelen envolver TODO el bloque en una sola cerca externa que a su vez
    contiene fences anidados (ej. snippets ```html dentro de un ```text
    exterior), así que se toma desde la primera apertura hasta la ÚLTIMA
    cerca del texto en vez de la primera coincidencia (que cortaría en el
    primer fence anidado)."""
    text = (text or "").strip()
    opening = re.match(r"^```[a-zA-Z]*\n", text)
    if not opening:
        return text
    start = opening.end()
    end = text.rfind("```")
    if end <= start:
        return text[start:].strip()
    return text[start:end].strip()


def _paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]


def _bullets(text):
    return [re.sub(r"^\s*[-*]\s*", "", line).strip()
            for line in (text or "").splitlines() if re.match(r"^\s*[-*]\s+\S", line)]


def parse_md_fix(md_path):
    """Parser best-effort para fixes legados en Markdown (formato nativo de
    source/prompts/claude-code/fixes: título + bullets de metadata + secciones
    ## libres). Normaliza al mismo shape de dict que ya usan
    print_native_briefing/run_gemini_engine para los fixes YAML, sin tocar el
    parser YAML existente."""
    with open(md_path, "r", encoding="utf-8") as f:
        content = f.read()

    title_match = re.match(r"(?m)^#\s+(.+)$", content)
    full_title = title_match.group(1).strip() if title_match else md_path.stem
    fix_id_match = re.match(r"^([\w.-]+)\s*[-—]", full_title)
    fix_id = fix_id_match.group(1) if fix_id_match else md_path.stem

    _, sections = _split_md_sections(content)

    purpose = None
    context_steps = []
    pasos = []
    can_modify = []
    cannot_modify = []
    verificacion = []

    for heading, body in sections.items():
        tokens = set(heading.split())
        if "archivos" in tokens:
            if "no" in tokens:
                cannot_modify.extend(_extract_file_bullets(body))
            else:
                can_modify.extend(_extract_file_bullets(body))
        elif "resolvemos" in heading:
            if purpose is None:
                purpose = body.strip()
        elif heading == "problema" or "evidencia" in heading:
            context_steps.extend(_paragraphs(body))
        elif "prompt" in tokens and "claude" in tokens:
            pasos.extend(_paragraphs(_extract_fenced_or_raw(body)))
        elif "instrucciones" in tokens and "implementacion" in heading:
            pasos.extend(_paragraphs(_extract_fenced_or_raw(body)))
        elif "valida" in heading or ("criterios" in tokens and "aceptacion" in tokens):
            verificacion.extend(_bullets(body) or _paragraphs(body))

    if purpose is None:
        purpose = context_steps[0] if context_steps else "Sin propósito especificado"

    return {
        "title": full_title,
        "meta": {
            "fix_id": fix_id,
            "purpose": purpose,
            "can_modify": can_modify,
            "cannot_modify": cannot_modify,
        },
        "preparacion_de_contexto_ia": context_steps or ["(sin contexto adicional en el fix original)"],
        "pasos_mecanicos": pasos or ["(No se encontró sección 'Prompt para Claude Code'; revisa el archivo .md completo.)"],
        "pruebas_de_verificacion": verificacion or ["(sin plan de verificación explícito; revisa el archivo .md completo)"],
    }


def load_fix_data(fix_path):
    """Carga y normaliza los datos de un fix. El parser YAML (yaml.safe_load)
    se mantiene exactamente igual para .yaml/.yml; los fixes .md legados se
    normalizan al mismo shape vía parse_md_fix sin tocar la rama YAML."""
    if fix_path.suffix in (".yaml", ".yml"):
        with open(fix_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    elif fix_path.suffix == ".md":
        return parse_md_fix(fix_path)
    raise ValueError(f"Formato de fix no soportado: {fix_path.suffix}")


def update_yaml_status(yaml_path, new_status="Resuelto"):
    """Actualiza el campo status dentro del archivo YAML."""
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            content = f.read()

        updated_content = re.sub(
            r"(status\s*:\s*)['\"]?\w+['\"]?",
            f"\\1{new_status}",
            content,
            count=1
        )

        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(updated_content)
        print(f"Estado del fix actualizado a '{new_status}' en {yaml_path.name}")
        return True
    except Exception as e:
        print(f"Error al actualizar estado en YAML: {e}")
        return False


def update_index_implemented(index_path, yaml_rel_path, fix_id):
    """Mueve el fix del listado de pendientes a Implementados en 00-indice.md."""
    if not index_path.exists():
        return False

    try:
        with open(index_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

        entry_idx = -1
        entry_line = ""

        filename = Path(yaml_rel_path).name
        for i, line in enumerate(lines):
            if filename in line or f"`{fix_id}-" in line or f"`{yaml_rel_path}`" in line:
                entry_idx = i
                entry_line = line.strip()
                break

        if entry_idx == -1:
            print(f"Advertencia: No se encontró la entrada para {filename} en el índice 00-indice.md.")
            entry_line = f"- `{yaml_rel_path}` - v1.0. **Resuelto.** Implementado vía exec-fix."
        else:
            lines.pop(entry_idx)

            if "**Resuelto.**" not in entry_line and "Implementado" not in entry_line:
                if " - v" in entry_line:
                    parts = entry_line.split(" - v", 1)
                    entry_line = f"{parts[0]} - v{parts[1].replace('v1.0.', 'v1.0. **Resuelto.**')}"
                    if "**Resuelto.**" not in entry_line:
                        entry_line = f"{entry_line} **Resuelto.**"
                else:
                    entry_line = f"{entry_line} - **Resuelto.**"

        imp_idx = -1
        for i, line in enumerate(lines):
            if "## Implementados" in line:
                imp_idx = i
                break

        if imp_idx == -1:
            lines.insert(2, "## Implementados\n\n")
            imp_idx = 2

        insert_pos = imp_idx + 1
        while insert_pos < len(lines) and lines[insert_pos].strip() == "":
            insert_pos += 1

        lines.insert(insert_pos, f"{entry_line}\n")

        with open(index_path, "w", encoding="utf-8") as f:
            f.writelines(lines)

        print("Índice 00-indice.md actualizado: fix movido a 'Implementados'.")
        return True
    except Exception as e:
        print(f"Error al actualizar el índice 00-indice.md: {e}")
        return False


def update_md_status(md_path, new_status):
    """Actualiza el estado (y la bitácora) de un fix legado en Markdown.
    new_status debe ser 'RESUELTO' o 'FALLIDO' (convención en mayúsculas ya
    usada por los fixes existentes: PENDIENTE / IMPLEMENTADO).
    No modifica source/prompts/claude-code/fixes/00-indice.md: su tabla es
    demasiado específica por proyecto para editarla de forma genérica; el
    agente debe actualizarla si aplica."""
    status_for_file = "IMPLEMENTADO" if new_status == "RESUELTO" else "FALLIDO"
    try:
        with open(md_path, "r", encoding="utf-8") as f:
            content = f.read()

        content, n = re.subn(
            r"(-\s*\*\*Estado:\*\*\s*`)[^`]+(`)",
            f"\\g<1>{status_for_file}\\g<2>",
            content,
            count=1
        )
        if n == 0:
            print(f"Advertencia: no se encontró el campo '**Estado:**' en {md_path.name}.")

        today = date.today().isoformat()
        if status_for_file == "IMPLEMENTADO":
            content = re.sub(
                r"(-\s*\*\*Implementado:\*\*\s*)null",
                f"\\g<1>`{today}`",
                content,
                count=1
            )

        version_match = re.search(r"-\s*\*\*Versi[oó]n del fix:\*\*\s*`([^`]+)`", content)
        version = version_match.group(1) if version_match else "N/A"
        # Captura el heading + TODAS las filas de la tabla (header, separador y datos)
        # para insertar la nueva fila al final, respetando el orden cronológico
        # ascendente (más antigua arriba, más reciente abajo) usado en los fixes existentes.
        bitacora_match = re.search(r"## Bit[aá]cora\s*\n(?:\|[^\n]*\n)+", content)
        if bitacora_match:
            new_row = f"| {version} | {today} | {status_for_file} | Actualizado vía exec-fix (motor native, --mark-{'resolved' if status_for_file == 'IMPLEMENTADO' else 'failed'}). |\n"
            insert_at = bitacora_match.end()
            content = content[:insert_at] + new_row + content[insert_at:]
        else:
            print(f"Advertencia: no se encontró tabla de Bitácora en {md_path.name}; no se agregó fila.")

        with open(md_path, "w", encoding="utf-8") as f:
            f.write(content)

        print(f"Estado del fix actualizado a '{status_for_file}' en {md_path.name} (formato Markdown legado).")
        print("Nota: no se modificó source/prompts/claude-code/fixes/00-indice.md — actualízalo si aplica.")
        return True
    except Exception as e:
        print(f"Error al actualizar estado en el fix Markdown: {e}")
        return False


def print_native_briefing(fix_key, fix_id, title, purpose, can_modify, cannot_modify, fix_data):
    """Imprime el brief de implementación para que el agente que invoca este script
    (Claude Code, Gemini u otro) aplique el fix directamente con sus propias herramientas.
    Este modo NO invoca ningún modelo externo ni requiere API keys."""
    context_ia = "\n".join(f"- {step}" for step in fix_data.get("preparacion_de_contexto_ia", []))
    pasos = "\n".join(f"- {step}" for step in fix_data.get("pasos_mecanicos", []))
    verificacion = "\n".join(f"- {step}" for step in fix_data.get("pruebas_de_verificacion", []))

    print("\n=== INSTRUCCIONES PARA EL AGENTE (motor: native) ===")
    print("No se ha invocado ningún modelo externo. TÚ, el agente que está ejecutando esta")
    print("sesión (Claude Code, Gemini u otro), debes implementar el fix usando tus propias")
    print("herramientas de lectura/edición de archivos y shell.\n")
    print(f"Fix: {fix_id} — {title}")
    print(f"Propósito: {purpose}\n")
    print("--- CONTEXTO Y ANÁLISIS PREVIO ---")
    print(context_ia or "(sin contexto adicional)")
    print("\n--- PASOS MECÁNICOS A IMPLEMENTAR ---")
    print(pasos or "(sin pasos definidos)")
    print("\n--- PLAN DE VERIFICACIÓN ---")
    print(verificacion or "(sin verificación definida)")
    print("\n--- REGLAS DE SEGURIDAD (respétalas aunque nadie las imponga por SDK) ---")
    print("SOLO puedes modificar estos archivos:")
    for f in can_modify:
        print(f"  - {f}")
    if cannot_modify:
        print("NUNCA modifiques estos archivos:")
        for f in cannot_modify:
            print(f"  - {f}")
    print("\nCuando termines de implementar y verificar el fix, marca su estado ejecutando:")
    print(f"  ./tools/fixes-agent/exec-fix {fix_key} --mark-resolved")
    print("(o --mark-failed si no se pudo completar el fix).\n")


async def run_gemini_engine(fix_data, can_modify, cannot_modify, allow_commands):
    """Motor opcional: delega la implementación completa a un agente autónomo de
    Antigravity/Gemini. Requiere `pip3 install google-antigravity` y GEMINI_API_KEY.
    Úsalo solo si quieres ejecución desatendida sin un agente conversacional al mando."""
    try:
        from google.antigravity import Agent, LocalAgentConfig
        from google.antigravity.hooks import policy
    except ImportError:
        print("Error: No se pudo importar 'google.antigravity'.")
        print("Instálalo con: pip3 install google-antigravity")
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: --engine gemini requiere la variable de entorno GEMINI_API_KEY.")
        print("Configúrala en tu entorno o en un archivo .env en la raíz del proyecto.")
        sys.exit(1)

    workspace_root = Path.cwd()
    can_modify_abs = [os.path.abspath(os.path.join(workspace_root, p)) for p in can_modify]
    cannot_modify_abs = [os.path.abspath(os.path.join(workspace_root, p)) for p in cannot_modify]

    def check_write_allowed(tool_args):
        keys = ["TargetFile", "AbsolutePath", "TargetPath", "file_path", "path", "Target"]
        path_val = None
        for k in keys:
            if k in tool_args:
                path_val = tool_args[k]
                break

        if not path_val:
            return True

        abs_path = os.path.abspath(path_val)

        for block in cannot_modify_abs:
            if abs_path == block or abs_path.startswith(block + os.sep):
                print(f"[POLÍTICA DE SEGURIDAD] Denegado acceso a archivo restringido: {abs_path}")
                return True

        for allow in can_modify_abs:
            if abs_path == allow or abs_path.startswith(allow + os.sep):
                return False

        print(f"[POLÍTICA DE SEGURIDAD] Denegado acceso fuera de can_modify: {abs_path}")
        return True

    write_tools = ["create_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"]
    policies = []

    for tool_name in write_tools:
        policies.append(
            policy.deny(
                tool_name,
                when=check_write_allowed,
                name=f"restrict_{tool_name}"
            )
        )

    if allow_commands:
        print("[POLÍTICA] Comandos de shell permitidos automáticamente.")
        policies.append(policy.allow("run_command"))
    else:
        print("[POLÍTICA] Comandos de shell requerirán confirmación.")
        policies.append(policy.confirm_run_command())

    context_ia = "\n".join([f"- {step}" for step in fix_data.get("preparacion_de_contexto_ia", [])])
    pasos = "\n".join([f"- {step}" for step in fix_data.get("pasos_mecanicos", [])])
    verificacion = "\n".join([f"- {step}" for step in fix_data.get("pruebas_de_verificacion", [])])

    instructions = f"""
    Eres un asistente de programación experto configurado con un alcance muy específico.
    Tu objetivo es implementar el fix técnico descrito en las siguientes instrucciones.

    --- CONTEXTO Y ANÁLISIS ---
    {context_ia}

    --- INSTRUCCIONES DE IMPLEMENTACIÓN ---
    {pasos}

    --- PLAN DE VERIFICACIÓN ---
    {verificacion}

    REGLAS DE SEGURIDAD CRÍTICAS:
    1. Solo tienes permitido modificar los archivos listados en la propiedad `can_modify`.
    2. Cualquier intento de modificar otros archivos será bloqueado por políticas de seguridad del SDK.
    3. Asegúrate de que el código compile y cumpla con las mejores prácticas.
    """

    config = LocalAgentConfig(
        system_instructions=instructions,
        policies=policies,
        api_key=api_key
    )

    print("\nIniciando agente de ejecución de fixes (Gemini/Antigravity)...")
    async with Agent(config) as agent:
        prompt = (
            "Comienza a implementar el fix. Revisa los archivos en tu alcance, "
            "aplica los pasos mecánicos de programación requeridos y verifica el resultado."
        )
        response = await agent.chat(prompt)

        async for chunk in response:
            print(chunk, end="", flush=True)
        print()

    print("\n--- Ejecución de Fix Completada ---")
    success = input("¿El fix se ejecutó y validó exitosamente? [y/N]: ").strip().lower()
    return success in ["y", "yes", "s", "si"]


def main():
    parser = argparse.ArgumentParser(
        description="Ejecuta un fix específico leyendo su archivo de prompt (YAML o Markdown "
                     "legado). Por defecto (motor 'native') no invoca ningún modelo: imprime "
                     "instrucciones para que el agente que te está atendiendo (Claude, Gemini, "
                     "etc.) implemente el fix."
    )
    parser.add_argument("fix_key", type=str, help="Clave del fix a ejecutar (ej. 82.1, admin-tenant-FIX-0040, o ruta al archivo)")
    parser.add_argument("--engine", choices=["native", "gemini"], default="native",
                         help="'native' (default): imprime el brief para que el agente actual implemente el fix. "
                              "'gemini': delega la implementación completa a un agente autónomo de Antigravity/Gemini "
                              "(requiere GEMINI_API_KEY).")
    parser.add_argument("--allow-commands", action="store_true", help="Solo aplica con --engine gemini.")
    parser.add_argument("--mark-resolved", action="store_true",
                         help="No ejecuta ningún motor: marca el fix como Resuelto y lo mueve en el índice.")
    parser.add_argument("--mark-failed", action="store_true",
                         help="No ejecuta ningún motor: marca el fix como Fallido sin moverlo en el índice.")
    args = parser.parse_args()

    config = load_config()
    fixes_dir = config.get("fixes_dir", "fixes")

    print(f"Buscando el archivo de fix para la clave '{args.fix_key}'...")
    yaml_path = find_fix_file(fixes_dir, args.fix_key)
    if not yaml_path or not yaml_path.exists():
        print(f"Error: No se pudo encontrar ningún archivo de fix (.yaml/.yml/.md) que coincida con '{args.fix_key}'.")
        sys.exit(1)

    is_md = yaml_path.suffix == ".md"
    print(f"Archivo de fix encontrado: {yaml_path}{' (formato Markdown legado)' if is_md else ''}")

    try:
        fix_data = load_fix_data(yaml_path)
    except Exception as e:
        print(f"Error al parsear el archivo de fix: {e}")
        sys.exit(1)

    meta = fix_data.get("meta", {})
    fix_id = meta.get("fix_id", "N/A")
    title = fix_data.get("title", "Fix sin título")
    purpose = meta.get("purpose", "Sin propósito especificado")
    can_modify = meta.get("can_modify", [])
    cannot_modify = meta.get("cannot_modify", [])

    fixes_path = Path(fixes_dir)
    yaml_rel_path = yaml_path.relative_to(fixes_path)
    index_path = fixes_path / "00-indice.md"

    if args.mark_resolved or args.mark_failed:
        if is_md:
            update_md_status(yaml_path, "RESUELTO" if args.mark_resolved else "FALLIDO")
        else:
            status = "Resuelto" if args.mark_resolved else "Fallido"
            update_yaml_status(yaml_path, status)
            if args.mark_resolved:
                update_index_implemented(index_path, str(yaml_rel_path), fix_id)
        print(f"\nFix '{fix_id}' marcado como {'Resuelto' if args.mark_resolved else 'Fallido'}.")
        return

    print(f"\n--- INFORMACIÓN DEL FIX ---")
    print(f"ID: {fix_id}")
    print(f"Título: {title}")
    print(f"Propósito: {purpose}")
    print(f"Archivos Permitidos (can_modify):")
    for file in can_modify:
        print(f"  - {file}")
    print(f"Archivos Restringidos (cannot_modify):")
    for file in cannot_modify:
        print(f"  - {file}")
    print(f"---------------------------\n")

    if args.engine == "gemini":
        success = asyncio.run(run_gemini_engine(fix_data, can_modify, cannot_modify, args.allow_commands))
        if success:
            if is_md:
                update_md_status(yaml_path, "RESUELTO")
            else:
                update_yaml_status(yaml_path, "Resuelto")
                update_index_implemented(index_path, str(yaml_rel_path), fix_id)
            print("\n¡Fix marcado como implementado exitosamente!")
        else:
            print("\nFix completado pero no marcado como exitoso. Estado sin cambios.")
    else:
        print_native_briefing(args.fix_key, fix_id, title, purpose, can_modify, cannot_modify, fix_data)


if __name__ == "__main__":
    main()
