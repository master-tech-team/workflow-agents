#!/usr/bin/env python3
import os
import sys
import yaml
import json
import argparse
import shutil
import re
import hashlib
import secrets
from pathlib import Path
from datetime import datetime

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

def detect_projects():
    """Detecta automáticamente si el repositorio es monorepo y lista sus proyectos."""
    cwd = Path.cwd()
    projects = []
    for sub in ["apps", "packages"]:
        p = cwd / sub
        if p.exists() and p.is_dir():
            for child in p.iterdir():
                if child.is_dir() and not child.name.startswith("."):
                    projects.append({
                        "name": f"{sub}-{child.name}",
                        "path": str(child.relative_to(cwd))
                    })
    for sub in ["frontend", "backend", "api", "web", "mobile"]:
        p = cwd / sub
        if p.exists() and p.is_dir():
            projects.append({"name": sub, "path": sub})
    src = cwd / "src"
    if src.exists() and src.is_dir() and not projects:
        projects.append({"name": "src", "path": "src"})
    if not projects:
        projects.append({"name": "shared", "path": ""})
    return projects

def slugify(text):
    text = re.sub(r'[^a-zA-Z0-9\s-]', '', text).lower()
    text = re.sub(r'[\s-]+', '-', text).strip('-')
    words = text.split('-')
    if len(words) > 5:
        text = "-".join(words[:5])
    return text or "legacy-fix"

def parse_legacy_file(file_path):
    """Parsea archivos legacy .yaml o .md para extraer metadata básica."""
    title = file_path.stem
    problem_desc = "Legacy fix imported."
    status = "archived" # Por defecto asumimos implementado si viene de histórico legacy
    project = "shared"
    legacy_ref_id = file_path.stem

    if file_path.suffix in [".yaml", ".yml"]:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                if data:
                    title = data.get("title", title)
                    meta = data.get("meta", {})
                    problem_desc = meta.get("purpose", problem_desc)
                    if isinstance(data.get("problem"), dict):
                        problem_desc = data.get("problem", {}).get("description", problem_desc)
                    
                    status_raw = data.get("status", meta.get("status", "implemented")).lower()
                    if status_raw in ["pendiente", "pending"]:
                        status = "pending"
                    else:
                        status = "archived"

                    affected = meta.get("affected_components", [])
                    if affected:
                        project = affected[0]
                    elif "project" in data and isinstance(data["project"], dict):
                        project = data["project"].get("key", project)
                    legacy_ref_id = data.get("fix_id", meta.get("fix_id", legacy_ref_id))
        except Exception:
            pass
    elif file_path.suffix == ".md":
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            title_match = re.search(r"(?m)^#\s+(.+)$", content)
            if title_match:
                title = title_match.group(1).strip()
            
            # Intentar buscar estado
            status_match = re.search(r"-\s*\*\*Estado:\*\*\s*`?([^`\n]+)`?", content)
            if status_match:
                status_raw = status_match.group(1).strip().lower()
                if "pend" in status_raw:
                    status = "pending"
                else:
                    status = "archived"

            # Intentar buscar propósito / problema
            purpose_match = re.search(r"## Contexto.*?\n(.*?)\n##", content, re.DOTALL | re.IGNORECASE)
            if purpose_match:
                problem_desc = purpose_match.group(1).strip()
        except Exception:
            pass

    return {
        "title": title,
        "problem_desc": problem_desc,
        "status": status,
        "project": project,
        "legacy_ref_id": legacy_ref_id
    }

def main():
    parser = argparse.ArgumentParser(description="Importa un directorio de fixes de una versión pasada convirtiéndolos al nuevo formato.")
    parser.add_argument("past_fixes_dir", type=str, help="Ruta de la carpeta con los fixes antiguos")
    args = parser.parse_args()

    past_path = Path(args.past_fixes_dir)
    if not past_path.exists() or not past_path.is_dir():
        print(f"Error: La ruta '{args.past_fixes_dir}' no existe o no es un directorio.")
        sys.exit(1)

    config = load_config()
    fixes_dir = config.get("fixes_dir", "prompts/ai/fixes")
    projects_list = config.get("projects", [])
    if not projects_list:
        projects_list = detect_projects()
        
    project_names = [p.get("name") if isinstance(p, dict) else p for p in projects_list]
    
    fixes_path = Path(fixes_dir)
    index_path = fixes_path / "00-index.yaml"
    
    # Asegurar estructura base
    fixes_path.mkdir(parents=True, exist_ok=True)
    if not index_path.exists():
        projects_dict = {}
        for proj in projects_list:
            name = proj.get("name") if isinstance(proj, dict) else proj
            path = proj.get("path") if isinstance(proj, dict) else ""
            projects_dict[name] = {
                "description": f"Proyecto {name}",
                "paths": [path] if path else []
            }
        
        index_data = {
            "index_version": "1.0",
            "base_path": str(fixes_dir),
            "last_updated": datetime.now().isoformat(timespec='seconds'),
            "projects": projects_dict,
            "fixes": []
        }
        with open(index_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)
    else:
        with open(index_path, "r", encoding="utf-8") as f:
            index_data = yaml.safe_load(f) or {"fixes": []}

    print(f"Escaneando carpeta de origen: {past_path}")
    yaml_files = list(past_path.glob("**/*.yaml")) + list(past_path.glob("**/*.yml"))
    md_files = list(past_path.glob("**/*.md"))
    
    # Excluir índices de origen
    yaml_files = [f for f in yaml_files if f.name not in ["00-indice.md", "00-index.yaml", "00-index.yml"]]
    md_files = [f for f in md_files if f.name not in ["00-indice.md", "00-index.yaml", "00-index.yml"]]
    
    all_files = yaml_files + md_files
    print(f"Se encontraron {len(all_files)} archivos de fix para importar.")
    
    imported_details = []
    imported_count = 0
    duplicates_count = 0
    
    # Para generar hashes y nombres únicos
    now = datetime.now()
    date_str = now.strftime("%Y%m%d")
    time_str = now.strftime("%H%M")

    for file_path in all_files:
        print(f"\nProcesando: {file_path.name}...")
        
        # Parsea el archivo antiguo
        parsed = parse_legacy_file(file_path)
        
        # Determinar proyecto
        project = parsed["project"]
        parent_name = file_path.parent.name
        if parent_name in project_names:
            project = parent_name
        elif project not in project_names:
            project = "shared"
                
        # Generar hash y nombre
        # Extraer hash existente del nombre si existe
        existing_hash_match = re.search(r"\b([a-f0-9]{8})\b", file_path.name.lower())
        if existing_hash_match:
            new_hash = existing_hash_match.group(1)
        else:
            # Generar sha256
            input_str = f"{project}:{parsed['title']}:{parsed['problem_desc']}:{file_path.name}"
            new_hash = hashlib.sha256(input_str.encode("utf-8")).hexdigest()[:8]

        slug = slugify(parsed["title"])
        new_fix_id = f"FX-{date_str}-{time_str}-{new_hash}-{slug}"

        # Buscar duplicados en el índice actual
        is_duplicate = False
        for existing in index_data.get("fixes", []):
            if existing.get("hash") == new_hash or existing.get("fix_id") == new_fix_id:
                is_duplicate = True
                break
            if existing.get("title") == parsed["title"]:
                is_duplicate = True
                break
            for ref in existing.get("legacy_references", []):
                if ref.get("old_id") == parsed["legacy_ref_id"]:
                    is_duplicate = True
                    break
            if is_duplicate:
                break
                
        if is_duplicate:
            print(f"  Advertencia: El fix '{parsed['title']}' ya está registrado. Saltando...")
            duplicates_count += 1
            continue

        new_filename = f"FX-{date_str}-{time_str}-{new_hash}-{slug}.yaml"
        
        # Carpeta destino
        dest_folder = fixes_path / project / parsed["status"]
        dest_folder.mkdir(parents=True, exist_ok=True)
        dest_file_path = dest_folder / new_filename

        # Convertir y guardar en el nuevo formato YAML
        yaml_content = {
            "fix_id": f"FX-{date_str}-{time_str}-{new_hash}-{slug}",
            "hash": new_hash,
            "status": "pending" if parsed["status"] == "pending" else "implemented",
            "project": {
                "key": project,
                "type": "unknown",
                "framework": "unknown"
            },
            "title": parsed["title"],
            "problem": {
                "description": parsed["problem_desc"],
                "symptoms": ["Importado de legacy"],
                "expected_behavior": "Comportamiento esperado antes del error"
            },
            "resolved_question": {
                "question": "¿Qué resolvimos en este fix?",
                "answer": "Importado del fix legacy."
            },
            "context": {
                "summary": "Importado",
                "related_fixes": [],
                "legacy_references": [
                    {
                        "old_id": parsed["legacy_ref_id"],
                        "old_path": str(file_path.relative_to(past_path))
                    }
                ]
            },
            "scope": {
                "affected_paths": [],
                "allowed_changes": [],
                "out_of_scope": []
            },
            "implementation": {
                "strategy": ["Estrategia original"],
                "steps": [f"Ver archivo original: {file_path.name}"]
            },
            "validation": {
                "commands": [],
                "manual_checks": [],
                "acceptance_criteria": []
            },
            "implementation_record": {
                "implemented_at": datetime.now().isoformat(timespec='seconds') if parsed["status"] == "archived" else None,
                "implemented_by": "import-context",
                "notes": "Importado del histórico legacy"
            }
        }

        try:
            with open(dest_file_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(yaml_content, f, allow_unicode=True, sort_keys=False)
            
            print(f"  Importado como: {dest_file_path.resolve().relative_to(Path.cwd().resolve())}")

            # Registrar en index_data
            if "fixes" not in index_data:
                index_data["fixes"] = []
                
            index_data["fixes"].append({
                "hash": new_hash,
                "fix_id": f"FX-{date_str}-{time_str}-{new_hash}-{slug}",
                "project_key": project,
                "status": parsed["status"],
                "title": parsed["title"],
                "path": str(dest_file_path.resolve().relative_to(Path.cwd().resolve())),
                "related_fixes": [],
                "legacy_references": [
                    {
                        "old_id": parsed["legacy_ref_id"],
                        "old_path": str(file_path.relative_to(past_path))
                    }
                ],
                "summary": parsed["problem_desc"][:100],
                "resolved": "Importado del histórico legacy."
            })
            
            imported_details.append({
                "old_path": str(file_path.relative_to(past_path)),
                "new_path": str(dest_file_path.resolve().relative_to(Path.cwd().resolve())),
                "fix_id": f"FX-{date_str}-{time_str}-{new_hash}-{slug}",
                "status": parsed["status"]
            })
            
            imported_count += 1
        except Exception as e:
            print(f"  Error al importar/guardar {file_path.name}: {e}")

    # Escribir índice actualizado
    index_data["last_updated"] = datetime.now().isoformat(timespec='seconds')
    with open(index_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(index_data, f, allow_unicode=True, sort_keys=False)

    # Crear el reporte de importación
    report_hash = secrets.token_hex(4)
    report_filename = f"import-report-{date_str}-{report_hash}.yaml"
    report_path = fixes_path / report_filename
    
    report_data = {
        "import_date": datetime.now().isoformat(timespec='seconds'),
        "source_directory": str(past_path.resolve()),
        "total_files_detected": len(all_files),
        "total_files_imported": imported_count,
        "duplicates_found": duplicates_count,
        "details": imported_details
    }
    
    try:
        with open(report_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(report_data, f, allow_unicode=True, sort_keys=False)
        print(f"\nReporte de importación generado en: {report_path.resolve().relative_to(Path.cwd().resolve())}")
    except Exception as e:
        print(f"\nError al escribir el reporte de importación: {e}")

    print(f"\nImportación completada. Se importaron {imported_count} de {len(all_files)} fixes.")
    if duplicates_count > 0:
        print(f"Se omitieron {duplicates_count} duplicados.")

    # Eliminar la carpeta origen para evitar duplicados
    if past_path.exists() and past_path.is_dir():
        if past_path.resolve() == fixes_path.resolve():
            print("\nLa carpeta origen es la misma que la carpeta de destino. No se eliminará la carpeta origen por seguridad.")
        elif fixes_path.resolve() in past_path.resolve().parents or past_path.resolve() in fixes_path.resolve().parents:
            print("\nLa carpeta de destino está dentro de la carpeta origen o viceversa. No se eliminará la carpeta origen por seguridad.")
        else:
            print(f"\nEliminando carpeta origen '{past_path}' para evitar duplicados...")
            try:
                shutil.rmtree(past_path)
                print("Carpeta origen eliminada con éxito.")
            except Exception as e:
                print(f"Advertencia: No se pudo eliminar la carpeta origen: {e}")

if __name__ == "__main__":
    main()
