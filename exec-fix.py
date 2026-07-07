#!/usr/bin/env python3
import os
import sys
import yaml
import argparse
import asyncio
import re
from pathlib import Path
from dotenv import load_dotenv

# Cargar variables de entorno
load_dotenv()

# Intentar importar google-antigravity
try:
    from google.antigravity import Agent, LocalAgentConfig
    from google.antigravity.hooks import policy
except ImportError:
    print("Error: No se pudo importar 'google.antigravity'.")
    print("Por favor, asegúrate de instalarlo con: pip3 install google-antigravity")
    sys.exit(1)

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

def find_yaml_by_key(fixes_dir, fix_key):
    """Busca el archivo YAML de fix que coincida con la clave proporcionada."""
    fixes_path = Path(fixes_dir)
    
    # Si la clave ya es un path directo y existe
    direct_path = Path(fix_key)
    if direct_path.exists() and direct_path.suffix in [".yaml", ".yml"]:
        return direct_path
    
    direct_fixes_path = fixes_path / fix_key
    if direct_fixes_path.exists() and direct_fixes_path.suffix in [".yaml", ".yml"]:
        return direct_fixes_path

    # Buscar coincidencia por nombre de archivo
    # e.g., si fix_key es "82.1", busca "*82.1*.yaml" recursivamente
    search_patterns = [
        f"{fix_key}.yaml",
        f"{fix_key}.yml",
        f"{fix_key}-*.yaml",
        f"{fix_key}-*.yml",
        f"*-{fix_key}-*.yaml",
        f"*-{fix_key}-*.yml",
        f"*{fix_key}*.yaml",
        f"*{fix_key}*.yml"
    ]
    
    for pattern in search_patterns:
        matches = list(fixes_path.glob(f"**/{pattern}"))
        if matches:
            # Si hay más de un match, preferimos el más corto o exacto
            matches.sort(key=lambda p: len(p.name))
            return matches[0]
            
    return None

def update_yaml_status(yaml_path, new_status="Resuelto"):
    """Actualiza el campo status dentro del archivo YAML."""
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            content = f.read()
            
        # Reemplazo seguro usando regex para no alterar comentarios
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
            
        # Identificar la línea correspondiente a este fix
        entry_idx = -1
        entry_line = ""
        
        # Buscar en todas las líneas
        # e.g. buscando "82.1-admin-switch-community-loader.yaml" o similar
        filename = Path(yaml_rel_path).name
        for i, line in enumerate(lines):
            if filename in line or f"`{fix_id}-" in line or f"`{yaml_rel_path}`" in line:
                entry_idx = i
                entry_line = line.strip()
                break
                
        if entry_idx == -1:
            print(f"Advertencia: No se encontró la entrada para {filename} en el índice 00-indice.md.")
            # Podemos intentar agregarla en Implementados de todas formas
            entry_line = f"- `{yaml_rel_path}` - v1.0. **Resuelto.** Implementado vía exec-fix."
        else:
            # Quitar la línea original del índice
            lines.pop(entry_idx)
            
            # Asegurar que tenga el texto de Resuelto/Implementado
            if "**Resuelto.**" not in entry_line and "Implementado" not in entry_line:
                # Insertar marca de resuelto
                if " - v" in entry_line:
                    parts = entry_line.split(" - v", 1)
                    entry_line = f"{parts[0]} - v{parts[1].replace('v1.0.', 'v1.0. **Resuelto.**')}"
                    if "**Resuelto.**" not in entry_line:
                        # Si no pudimos meter el v1.0, lo metemos al final
                        entry_line = f"{entry_line} **Resuelto.**"
                else:
                    entry_line = f"{entry_line} - **Resuelto.**"
            
        # Buscar la sección ## Implementados
        imp_idx = -1
        for i, line in enumerate(lines):
            if "## Implementados" in line:
                imp_idx = i
                break
                
        if imp_idx == -1:
            # Si no hay sección de implementados, crearla al inicio
            lines.insert(2, "## Implementados\n\n")
            imp_idx = 2
            
        # Insertar la entrada justo debajo de ## Implementados (después de líneas en blanco)
        insert_pos = imp_idx + 1
        while insert_pos < len(lines) and lines[insert_pos].strip() == "":
            insert_pos += 1
            
        # Añadir al inicio del listado de implementados
        lines.insert(insert_pos, f"{entry_line}\n")
        
        with open(index_path, "w", encoding="utf-8") as f:
            f.writelines(lines)
            
        print("Índice 00-indice.md actualizado: fix movido a 'Implementados'.")
        return True
    except Exception as e:
        print(f"Error al actualizar el índice 00-indice.md: {e}")
        return False

async def main_async():
    parser = argparse.ArgumentParser(description="Ejecuta un fix específico leyendo su prompt YAML y aplicando los cambios con Antigravity.")
    parser.add_argument("fix_key", type=str, help="Clave del fix a ejecutar (ej. 82.1, stripe-webhook, o ruta al YAML)")
    parser.add_argument("--allow-commands", action="store_true", help="Permite la ejecución automática de comandos en el shell")
    args = parser.parse_args()

    # Cargar config
    config = load_config()
    fixes_dir = config.get("fixes_dir", "fixes")
    
    # Validar API key
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("Error: La variable de entorno GEMINI_API_KEY no está configurada.")
        print("Por favor configúrala en tu entorno o en un archivo .env.")
        sys.exit(1)

    print(f"Buscando el archivo YAML para la clave '{args.fix_key}'...")
    yaml_path = find_yaml_by_key(fixes_dir, args.fix_key)
    if not yaml_path or not yaml_path.exists():
        print(f"Error: No se pudo encontrar ningún archivo de fix que coincida con '{args.fix_key}'.")
        sys.exit(1)

    print(f"Archivo de fix encontrado: {yaml_path}")
    
    # Cargar y parsear el YAML
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            fix_data = yaml.safe_load(f)
    except Exception as e:
        print(f"Error al parsear el archivo YAML: {e}")
        sys.exit(1)

    # Validar campos básicos
    meta = fix_data.get("meta", {})
    fix_id = meta.get("fix_id", "N/A")
    title = fix_data.get("title", "Fix sin título")
    purpose = meta.get("purpose", "Sin propósito especificado")
    can_modify = meta.get("can_modify", [])
    cannot_modify = meta.get("cannot_modify", [])
    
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

    # Confirmar ejecución interactiva
    confirm = input("¿Deseas proceder a ejecutar este fix de forma autónoma? [y/N]: ").strip().lower()
    if confirm not in ["y", "yes", "s", "si"]:
        print("Ejecución cancelada por el usuario.")
        sys.exit(0)

    # Preparar rutas absolutas para políticas de seguridad
    workspace_root = Path.cwd()
    can_modify_abs = [os.path.abspath(os.path.join(workspace_root, p)) for p in can_modify]
    cannot_modify_abs = [os.path.abspath(os.path.join(workspace_root, p)) for p in cannot_modify]

    # Predicado de seguridad para restringir escrituras
    def check_write_allowed(tool_args):
        # Buscar el argumento de la ruta
        keys = ["TargetFile", "AbsolutePath", "TargetPath", "file_path", "path", "Target"]
        path_val = None
        for k in keys:
            if k in tool_args:
                path_val = tool_args[k]
                break
                
        if not path_val:
            # Denegar si no encontramos la ruta en una herramienta de escritura
            return True 
            
        abs_path = os.path.abspath(path_val)
        
        # 1. Denegar explícitamente si está en cannot_modify
        for block in cannot_modify_abs:
            if abs_path == block or abs_path.startswith(block + os.sep):
                print(f"[POLÍTICA DE SEGURIDAD] Denegado acceso a archivo restringido: {abs_path}")
                return True
                
        # 2. Permitir si está en can_modify
        for allow in can_modify_abs:
            if abs_path == allow or abs_path.startswith(allow + os.sep):
                return False # No denegar (permitir)
                
        # 3. Denegar cualquier otro archivo fuera de can_modify por seguridad
        print(f"[POLÍTICA DE SEGURIDAD] Denegado acceso fuera de can_modify: {abs_path}")
        return True

    # Definir políticas de seguridad en el SDK
    write_tools = ["create_file", "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content"]
    policies = []
    
    # Agregar restricciones a las herramientas de escritura
    for tool_name in write_tools:
        policies.append(
            policy.deny(
                tool_name,
                when=check_write_allowed,
                name=f"restrict_{tool_name}"
            )
        )
        
    # Política para comandos del sistema
    if args.allow_commands:
        print("[POLÍTICA] Comandos de shell permitidos automáticamente.")
        policies.append(policy.allow("run_command"))
    else:
        print("[POLÍTICA] Comandos de shell requerirán confirmación.")
        policies.append(policy.confirm_run_command())

    # Construir instrucciones de sistema unificadas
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

    # Configuración del agente
    config = LocalAgentConfig(
        system_instructions=instructions,
        policies=policies,
        api_key=api_key
    )

    print("\nIniciando agente de ejecución de fixes...")
    async with Agent(config) as agent:
        prompt = (
            "Comienza a implementar el fix. Revisa los archivos en tu alcance, "
            "aplica los pasos mecánicos de programación requeridos y verifica el resultado."
        )
        response = await agent.chat(prompt)
        
        # Mostrar pensamientos y respuesta en tiempo real
        async for chunk in response:
            print(chunk, end="", flush=True)
        print()

    # Preguntar confirmación de éxito de ejecución
    print("\n--- Ejecución de Fix Completada ---")
    success = input("¿El fix se ejecutó y validó exitosamente? [y/N]: ").strip().lower()
    if success in ["y", "yes", "s", "si"]:
        # Calcular rutas relativas para el índice
        fixes_path = Path(fixes_dir)
        yaml_rel_path = yaml_path.relative_to(fixes_path)
        index_path = fixes_path / "00-indice.md"
        
        # Actualizar YAML a Resuelto
        update_yaml_status(yaml_path, "Resuelto")
        
        # Mover a Implementados en el índice
        update_index_implemented(index_path, str(yaml_rel_path), fix_id)
        
        print("\n¡Fix marcado como implementado exitosamente!")
    else:
        print("\nFix completado pero no marcado como exitoso. Estado sin cambios.")

def main():
    asyncio.run(main_async())

if __name__ == "__main__":
    main()
