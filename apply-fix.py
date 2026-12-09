#!/usr/bin/env python3
import os
import sys
import yaml
import json
import argparse
import asyncio
import re
import subprocess
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

def load_config():
    """Carga la configuración desde fixes-config.yaml."""
    default_config = {
        "fixes_dir": "prompts/ai/fixes",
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
    """Busca el archivo de fix que coincida con la clave/hash proporcionada."""
    fixes_path = Path(fixes_dir)

    direct_path = Path(fix_key)
    if direct_path.exists() and direct_path.is_file():
        return direct_path

    direct_fixes_path = fixes_path / fix_key
    if direct_fixes_path.exists() and direct_fixes_path.is_file():
        return direct_fixes_path

    search_patterns = [
        f"*{fix_key}*.yaml",
        f"*{fix_key}*.yml",
        f"*{fix_key}*.md",
    ]

    matches = []
    for pattern in search_patterns:
        matches.extend(list(fixes_path.glob(f"**/{pattern}")))

    if matches:
        matches.sort(key=lambda p: len(p.name))
        return matches[0]

    return None

def get_git_branch():
    try:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
        return res.stdout.strip()
    except Exception:
        return "main"

def get_author():
    try:
        res = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, check=True)
        if res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    try:
        return os.getlogin() or os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"
    except Exception:
        return os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"

def parse_md_fix(md_path):
    """Parser best-effort para fixes legados en Markdown."""
    with open(md_path, "r", encoding="utf-8") as f:
        content = f.read()

    title_match = re.search(r"(?m)^#\s+(.+)$", content)
    full_title = title_match.group(1).strip() if title_match else md_path.stem
    
    # Extraer campos sencillos
    fix_id_match = re.search(r"-\s*\*\*ID del fix:\*\*\s*`?([^`\n]+)`?", content)
    fix_id = fix_id_match.group(1).strip() if fix_id_match else md_path.stem
    
    return {
        "fix_id": fix_id,
        "hash": fix_id.split("-")[-2] if "-" in fix_id else fix_id,
        "status": "pending",
        "title": full_title,
        "problem": {
            "description": "Legacy Markdown Fix"
        },
        "resolved_question": {
            "answer": "Implementado"
        },
        "scope": {
            "affected_paths": []
        },
        "implementation": {
            "steps": ["Revisa las instrucciones del archivo Markdown"]
        },
        "validation": {
            "commands": []
        }
    }

def load_fix_data(fix_path):
    if fix_path.suffix in (".yaml", ".yml"):
        with open(fix_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    elif fix_path.suffix == ".md":
        return parse_md_fix(fix_path)
    raise ValueError(f"Formato de fix no soportado: {fix_path.suffix}")

def is_test_file_for_allowed_path(path_val, allowed_paths):
    """
    Determina si un archivo de destino de escritura parece ser un archivo de prueba
    para alguno de los archivos permitidos en scope.affected_paths.
    """
    path_val = os.path.abspath(path_val)
    path_name = os.path.basename(path_val).lower()
    
    # 1. Comprobar si parece un archivo de pruebas por su nombre o ruta
    is_test_candidate = (
        "test" in path_name or 
        "spec" in path_name or 
        "tests" in path_val.replace("\\", "/").split("/") or
        "test" in path_val.replace("\\", "/").split("/")
    )
    if not is_test_candidate:
        return False
        
    # 2. Extraer nombre base limpio del archivo de prueba (ej: test_user.py -> user, user.test.js -> user)
    clean_test = re.sub(r'^(test[_-]|test|spec)', '', path_name)
    clean_test = re.sub(r'\.(test|spec)\.[a-zA-Z0-9]+$', '', clean_test)
    clean_test = re.sub(r'\.[a-zA-Z0-9]+$', '', clean_test)
    clean_test = clean_test.strip("_-")
    
    if not clean_test:
        return False

    for allow in allowed_paths:
        allow_name = os.path.basename(allow).lower()
        clean_allow = re.sub(r'\.[a-zA-Z0-9]+$', '', allow_name)
        if not clean_allow:
            continue
            
        # Coincidencia si el nombre base limpio de uno está en el otro
        if clean_allow in clean_test or clean_test in clean_allow:
            return True
            
    return False

def update_yaml_status_and_record(yaml_path, new_status="implemented", modified_files=None, validations=None, notes=None):
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        data["status"] = new_status

        record = data.get("implementation_record") or {}
        if not isinstance(record, dict):
            record = {}

        record["implemented_at"] = datetime.now().isoformat(timespec='seconds')
        record["implemented_by"] = get_author()
        record["git_branch"] = get_git_branch()
        try:
            res = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
            record["commit_hash"] = res.stdout.strip()
        except Exception:
            record["commit_hash"] = "unknown"

        # Si se proveen archivos modificados, usarlos. Si no, conservar existentes o detectarlos mediante git status
        if modified_files is not None:
            record["modified_files"] = modified_files
        elif not record.get("modified_files"):
            git_modified = []
            try:
                res = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
                for line in res.stdout.splitlines():
                    if len(line) > 3:
                        state = line[:2]
                        file_path = line[3:].strip()
                        if any(c in state for c in ["M", "A", "R", "?"]):
                            if os.path.isfile(file_path):
                                git_modified.append(file_path)
            except Exception:
                pass
            record["modified_files"] = git_modified

        # Conservar o actualizar validaciones ejecutadas
        if validations is not None:
            record["validations_run"] = validations
        elif "validations_run" not in record:
            record["validations_run"] = []

        record["result"] = "success" if new_status == "implemented" else "failed"

        # Conservar o actualizar notas de implementación
        has_tests = any("test" in os.path.basename(f).lower() or "spec" in os.path.basename(f).lower() for f in record.get("modified_files", []))
        default_note = "Implementado vía apply-fix"
        if has_tests:
            default_note += " (se incluyeron pruebas unitarias)"

        if notes is not None:
            record["notes"] = notes
        elif not record.get("notes") or record.get("notes") == "Implementado vía apply-fix":
            record["notes"] = default_note

        data["implementation_record"] = record

        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)

        return True
    except Exception as e:
        print(f"Error al actualizar YAML {yaml_path}: {e}")
        return False

def move_fix_file(yaml_path, new_status="implemented"):
    if "pending" in yaml_path.parts:
        parts = list(yaml_path.parts)
        idx = len(parts) - 1 - parts[::-1].index("pending")
        parts[idx] = new_status
        new_path = Path(*parts)
        new_path.parent.mkdir(parents=True, exist_ok=True)
        yaml_path.rename(new_path)
        print(f"Archivo de fix movido a: {new_status}/")
        return new_path
    return yaml_path

def update_index_implemented(index_path, hash_code, new_path_rel, new_status="implemented", summary_info=None):
    if not index_path.exists():
        return False

    try:
        with open(index_path, "r", encoding="utf-8") as f:
            index_data = yaml.safe_load(f) or {}

        fixes_list = index_data.get("fixes", [])
        updated = False
        for fix in fixes_list:
            if fix.get("hash") == hash_code or fix.get("fix_id") == hash_code or Path(fix.get("path")).name == Path(new_path_rel).name:
                fix["status"] = new_status
                fix["path"] = str(new_path_rel)
                if summary_info:
                    fix["resolved"] = summary_info.get("resolved", "")
                updated = True
                break

        if not updated and summary_info:
            fixes_list.append({
                "hash": hash_code,
                "fix_id": summary_info.get("fix_id"),
                "project_key": summary_info.get("project_key", "shared"),
                "status": new_status,
                "title": summary_info.get("title", ""),
                "path": str(new_path_rel),
                "related_fixes": [],
                "legacy_references": [],
                "summary": summary_info.get("summary", ""),
                "resolved": summary_info.get("resolved", "")
            })

        index_data["fixes"] = fixes_list
        index_data["last_updated"] = datetime.now().isoformat(timespec='seconds')

        with open(index_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)

        return True
    except Exception as e:
        print(f"Error al actualizar 00-index.yaml: {e}")
        return False

def print_native_briefing(fix_key, fix_data):
    fix_id = fix_data.get("fix_id")
    title = fix_data.get("title", "Fix sin título")
    
    problem = fix_data.get("problem") or {}
    problem_desc = problem.get("description") if isinstance(problem, dict) else problem

    resolved_q = fix_data.get("resolved_question") or {}
    resolved_ans = resolved_q.get("answer") if isinstance(resolved_q, dict) else ""

    scope = fix_data.get("scope") or {}
    can_modify = scope.get("affected_paths") or []
    cannot_modify = scope.get("out_of_scope") or []

    impl = fix_data.get("implementation") or {}
    steps = impl.get("steps") or []

    val = fix_data.get("validation") or {}
    commands = val.get("commands") or []

    print("\n=== INSTRUCCIONES PARA EL AGENTE (motor: native) ===")
    print("No se ha invocado ningún modelo externo. TÚ, el agente que está ejecutando esta")
    print("sesión, debes implementar el fix usando tus propias herramientas de edición y shell.\n")
    print(f"Fix: {fix_id} — {title}")
    print(f"Propósito: {problem_desc}\n")
    print(f"¿Qué resolvimos en este fix?: {resolved_ans}\n")

    print("--- PASOS MECÁNICOS A IMPLEMENTAR ---")
    for step in steps:
        print(f"- {step}")

    print("\n--- PLAN DE VERIFICACIÓN ---")
    for cmd in commands:
        print(f"- {cmd}")

    print("\n--- PRUEBAS UNITARIAS Y DOCUMENTACIÓN DE CONTEXTO ---")
    print("1. Identifica todos los archivos de código fuente modificados.")
    print("2. Localiza o crea el archivo de pruebas unitarias correspondiente (ej. `nombre_archivo.test.ext`, `nombre_archivo.spec.ext`, `test_nombre_archivo.ext`, o en carpetas `test/`/`tests/`).")
    print("3. Si no existe, créalo con pruebas básicas de correctitud. Si ya existe, actualízalo agregando casos de prueba que cubran la nueva lógica, flujos alternativos y escenarios de error.")
    print("4. Documenta estas pruebas con comentarios explicando los nuevos casos de prueba y enlázalos al ID de fix para contexto futuro.")
    print("5. Obligatorio: Ejecuta las pruebas unitarias inmediatamente después de crearlas/actualizarlas y verifica que todo esté correcto y pase sin problemas (que todo esté 'cool').")

    print("\n--- REGLAS DE SEGURIDAD ---")
    print("SOLO puedes modificar estos archivos y sus correspondientes archivos de prueba:")
    for f in can_modify:
        print(f"  - {f}")
    if cannot_modify:
        print("NUNCA modifiques estos archivos:")
        for f in cannot_modify:
            print(f"  - {f}")

    print(f"\nCuando termines de implementar, crear/actualizar pruebas y verificar el fix, marca su estado ejecutando:")
    print(f"  ./tools/fixes-agent/apply-fix {fix_key} --mark-resolved")
    print("(o --mark-failed si no se pudo completar el fix).\n")

async def run_gemini_engine(fix_data, can_modify, cannot_modify, allow_commands):
    try:
        from google.antigravity import Agent, LocalAgentConfig
        from google.antigravity.hooks import policy
    except ImportError:
        print("Error: No se pudo importar 'google.antigravity'.")
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: --engine gemini requiere la variable de entorno GEMINI_API_KEY.")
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
        # Excepción especial para scripts de build/despliegue (permitido crear/modificar en .ia/results/scripts/ para registrar nuevos elementos a desplegar)
        target_dir = os.path.abspath(os.path.join(workspace_root, ".ia/results/scripts"))
        if abs_path == target_dir or abs_path.startswith(target_dir + os.sep):
            return False

        for block in cannot_modify_abs:
            if abs_path == block or abs_path.startswith(block + os.sep):
                return True
        for allow in can_modify_abs:
            if abs_path == allow or abs_path.startswith(allow + os.sep):
                return False
        if is_test_file_for_allowed_path(abs_path, can_modify_abs):
            return False
        return True

    write_tools = ["create_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"]
    policies = []
    for tool_name in write_tools:
        policies.append(policy.deny(tool_name, when=check_write_allowed, name=f"restrict_{tool_name}"))

    if allow_commands:
        policies.append(policy.allow("run_command"))
    else:
        policies.append(policy.confirm_run_command())

    steps = "\n".join([f"- {step}" for step in fix_data.get("implementation", {}).get("steps", [])])
    commands = "\n".join([f"- {cmd}" for cmd in fix_data.get("validation", {}).get("commands", [])])

    instructions = f"""
    Eres un asistente de programación experto configurado con un alcance muy específico.
    Tu objetivo es implementar el fix técnico descrito en las siguientes instrucciones.

    --- INSTRUCCIONES DE IMPLEMENTACIÓN ---
    {steps}

    --- PLAN DE VERIFICACIÓN ---
    {commands}

    --- PRUEBAS UNITARIAS Y DOCUMENTACIÓN DE CONTEXTO ---
    1. Identifica todos los archivos de código fuente modificados para implementar el fix.
    2. Localiza o crea el archivo de pruebas unitarias correspondiente (ej. `nombre_archivo.test.ext`, `nombre_archivo.spec.ext`, `test_nombre_archivo.ext`, o en carpetas `test/`/`tests/`). Si no existe, créalo con pruebas básicas de correctitud.
    3. Si ya existe, actualízalo agregando casos de prueba que cubran la nueva lógica, flujos alternativos y escenarios de error relacionados con este fix.
    4. Añade comentarios explícitos en el código de prueba explicando el propósito de los nuevos casos de prueba y enlázalos al ID de fix ({fix_data.get('fix_id', 'el fix')}) para contexto futuro.
    5. Obligatorio: Ejecuta las pruebas unitarias inmediatamente después de crearlas/actualizarlas y verifica que todo esté correcto y pase sin problemas (que todo esté cool).
    6. Asegúrate de incluir los archivos de prueba creados o modificados en la lista de archivos modificados.

    --- ANÁLISIS DE VULNERABILIDADES DEL CAMBIO (OBLIGATORIO) ---
    Antes de terminar, revisa como atacante el diff completo del fix (`git diff` y archivos nuevos):
    1. Evalúa cada superficie nueva o modificada desde: anónimo, autenticado sin membresía, usuario de otro tenant, rol inferior del mismo tenant y admin que intenta afectar otro tenant o escalar privilegios.
    2. Verifica: RLS habilitado y `WITH CHECK` sin cambio de tenant ni de columnas de privilegio; funciones SECURITY DEFINER con `search_path` fijo, autorización contra `auth.uid()` y sin EXECUTE para PUBLIC/anon; endpoints con autenticación, autorización sobre el recurso (sin IDOR), webhooks firmados, rate limit, sin open redirect/SSRF ni HTML sin escapar; frontend sin `innerHTML`/secretos y con el backend rechazando lo que la UI oculta; nunca autorizar por dominio de correo ni por `user_metadata`; sin secretos en código o logs; funciones nuevas incluidas en la lista de despliegue.
    3. Agrega al menos una prueba negativa por superficie sensible nueva (el ataque debe fallar) y ejecútala.
    4. Hallazgos dentro de `can_modify`: corrígelos aquí. Fuera de alcance: no los toques. Los Críticos/Altos se reportan como fix derivado propio "Seguridad: <hallazgo> (detectado en {fix_data.get('fix_id', 'el fix')})"; los Medios/Bajos se agrupan en un solo fix derivado "Seguridad: <N> hallazgos menores (detectado en {fix_data.get('fix_id', 'el fix')})" (o en el security-backlog.md de su implementación). Si hay uno Crítico/Alto introducido por este fix que no puedas corregir, detente y pide decisión al desarrollador.
    5. Incluye en el informe final una sección "Seguridad" (superficies, hallazgos con severidad y estado, pruebas negativas) y regístrala en `implementation_record.security_review`.

    --- REGLAS DE DESPLIEGUE ---
    Si durante la implementación se crea algún nuevo elemento que se tenga que desplegar (por ejemplo, una nueva Edge Function o un nuevo proyecto/frontend), debe agregarse al archivo `.ia/results/scripts/build-all.js` (ubicado dentro de la carpeta `.ia` de los archivos generados). Antes de crear o actualizar dicho archivo, **debes leer las reglas de formato y la plantilla base** en `.ia/results/scripts/build-all.md` (o en la plantilla de herramientas `.ia/shared/fixes/templates/build-all.md` si no existiera en el repositorio de destino). Este archivo y su documentación complementaria son excepciones a la regla de seguridad y está permitido modificarlos/crearlos.

    REGLAS DE SEGURIDAD CRÍTICAS:
    1. Solo tienes permitido modificar los archivos listados en `can_modify` y sus correspondientes archivos de pruebas unitarias (con la excepción de cualquier archivo bajo `.ia/results/scripts/` para registrar nuevos elementos desplegables si corresponde).
    2. Cualquier intento de modificar otros archivos será bloqueado por políticas de seguridad del SDK.
    """

    config = LocalAgentConfig(
        system_instructions=instructions,
        policies=policies,
        api_key=api_key
    )

    print("\nIniciando agente de ejecución de fixes (Gemini/Antigravity)...")
    async with Agent(config) as agent:
        prompt = "Comienza a implementar el fix."
        response = await agent.chat(prompt)
        async for chunk in response:
            print(chunk, end="", flush=True)
        print()

    success = input("¿El fix se ejecutó y validó exitosamente? [y/N]: ").strip().lower()
    return success in ["y", "yes", "s", "si"]

def main():
    parser = argparse.ArgumentParser(
        description="Ejecuta/aplica un fix específico leyendo su archivo de prompt (YAML o Markdown legado)."
    )
    parser.add_argument("fix_key", type=str, help="Clave del fix o hash corto a aplicar")
    parser.add_argument("--engine", choices=["native", "gemini"], default="native",
                         help="'native' (default): imprime el brief. 'gemini': delega la implementación a un agente de Gemini.")
    parser.add_argument("--allow-commands", action="store_true", help="Solo aplica con --engine gemini.")
    parser.add_argument("--mark-resolved", action="store_true",
                         help="Marca el fix como implemented en YAML y lo mueve en el disco e índice.")
    parser.add_argument("--mark-failed", action="store_true",
                         help="Marca el fix como failed.")
    args = parser.parse_args()

    config = load_config()
    fixes_dir = config.get("fixes_dir", "prompts/ai/fixes")

    print(f"Buscando el archivo de fix para la clave '{args.fix_key}'...")
    yaml_path = find_fix_file(fixes_dir, args.fix_key)
    if not yaml_path or not yaml_path.exists():
        print(f"Error: No se pudo encontrar ningún archivo de fix que coincida con '{args.fix_key}'.")
        sys.exit(1)

    print(f"Archivo de fix encontrado: {yaml_path}")

    try:
        fix_data = load_fix_data(yaml_path)
    except Exception as e:
        print(f"Error al parsear el archivo de fix: {e}")
        sys.exit(1)

    fix_id = fix_data.get("fix_id", yaml_path.stem)
    hash_val = fix_data.get("hash", fix_id.split("-")[-2] if "-" in fix_id else fix_id)
    title = fix_data.get("title", "Fix sin título")
    status = fix_data.get("status", "pending")
    
    project = fix_data.get("project", {})
    project_key = project.get("key", "shared") if isinstance(project, dict) else project
    
    scope = fix_data.get("scope") or {}
    can_modify = scope.get("affected_paths") or []
    cannot_modify = scope.get("out_of_scope") or []

    index_path = Path(fixes_dir) / "00-index.yaml"

    if args.mark_resolved or args.mark_failed:
        new_status = "implemented" if args.mark_resolved else "failed"
        update_yaml_status_and_record(yaml_path, new_status, modified_files=None)
        
        # Mover archivo de pending a implemented/failed
        new_path = yaml_path
        if args.mark_resolved:
            new_path = move_fix_file(yaml_path, "implemented")
        
        # Actualizar índice
        new_path_rel = new_path.resolve().relative_to(Path.cwd().resolve())
        summary_info = {
            "fix_id": fix_id,
            "project_key": project_key,
            "title": title,
            "summary": fix_data.get("problem", {}).get("description", "")[:100] if isinstance(fix_data.get("problem"), dict) else "",
            "resolved": fix_data.get("resolved_question", {}).get("answer", "") if isinstance(fix_data.get("resolved_question"), dict) else ""
        }
        update_index_implemented(index_path, hash_val, new_path_rel, new_status, summary_info)
        
        print(f"\nFix '{fix_id}' marcado como '{new_status}' exitosamente.")
        return

    if status not in ["pending", "approved"]:
        print(f"Advertencia: El estado del fix es '{status}'. Normalmente solo se aplican fixes en estado 'pending' o 'approved'.")

    if args.engine == "gemini":
        success = asyncio.run(run_gemini_engine(fix_data, can_modify, cannot_modify, args.allow_commands))
        if success:
            update_yaml_status_and_record(yaml_path, "implemented")
            new_path = move_fix_file(yaml_path, "implemented")
            new_path_rel = new_path.resolve().relative_to(Path.cwd().resolve())
            summary_info = {
                "fix_id": fix_id,
                "project_key": project_key,
                "title": title,
                "summary": fix_data.get("problem", {}).get("description", "")[:100] if isinstance(fix_data.get("problem"), dict) else "",
                "resolved": fix_data.get("resolved_question", {}).get("answer", "") if isinstance(fix_data.get("resolved_question"), dict) else ""
            }
            update_index_implemented(index_path, hash_val, new_path_rel, "implemented", summary_info)
            print("\n¡Fix implementado y marcado como implemented!")
        else:
            print("\nEl fix no fue marcado como exitoso.")
    else:
        print_native_briefing(args.fix_key, fix_data)

if __name__ == "__main__":
    main()
