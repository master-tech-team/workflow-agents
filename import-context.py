#!/usr/bin/env python3
import os
import sys
import yaml
import argparse
import shutil
import re
from pathlib import Path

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

def update_yaml_status_resolved(yaml_path):
    """Actualiza el estado de un fix a Resuelto en su archivo YAML."""
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            content = f.read()
        
        # Reemplazar status a Resuelto
        updated_content = re.sub(
            r"(status\s*:\s*)['\"]?\w+['\"]?",
            r"\1Resuelto",
            content,
            count=1
        )
        
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(updated_content)
        return True
    except Exception as e:
        print(f"Error al actualizar estado en YAML {yaml_path.name}: {e}")
        return False

def add_to_index_implemented(index_path, yaml_rel_path, title, purpose):
    """Agrega una entrada para el fix importado en ## Implementados dentro de 00-indice.md."""
    if not index_path.exists():
        return False
        
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            content = f.read()
            
        filename = Path(yaml_rel_path).name
        
        # Si ya está registrado en el índice, no hacer nada o reportarlo
        if filename in content:
            # Si ya está, pero queremos asegurarnos de que esté como Implementado:
            # (El comportamiento simple es no duplicar)
            return True
            
        lines = content.splitlines()
        
        # Buscar ## Implementados
        imp_idx = -1
        for i, line in enumerate(lines):
            if "## Implementados" in line:
                imp_idx = i
                break
                
        if imp_idx == -1:
            lines.insert(2, "## Implementados\n")
            imp_idx = 2
            
        # Preparar la nueva entrada
        # Extraer ID del título o usar el nombre del archivo
        fix_id_match = re.search(r"Fix\s+([\w.-]+)", title)
        fix_id = fix_id_match.group(1) if fix_id_match else filename.split("-")[0]
        
        # Limpiar el título quitando "Fix X —"
        display_title = title
        if " — " in title:
            display_title = title.split(" — ", 1)[1]
        elif " - " in title:
            display_title = title.split(" - ", 1)[1]
            
        # Armar la línea del índice
        entry = f"- `{yaml_rel_path}` - v1.0. **Resuelto.** {display_title} — {purpose}"
        
        # Insertar debajo de ## Implementados
        insert_pos = imp_idx + 1
        while insert_pos < len(lines) and lines[insert_pos].strip() == "":
            insert_pos += 1
            
        lines.insert(insert_pos, entry)
        
        with open(index_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
            
        return True
    except Exception as e:
        print(f"Error al registrar en el índice: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Importa un directorio de fixes de una versión pasada marcándolos como Implementados.")
    parser.add_argument("past_fixes_dir", type=str, help="Ruta de la carpeta con los fixes aplicados de la versión anterior")
    args = parser.parse_args()

    past_path = Path(args.past_fixes_dir)
    if not past_path.exists() or not past_path.is_dir():
        print(f"Error: La ruta '{args.past_fixes_dir}' no existe o no es un directorio.")
        sys.exit(1)

    config = load_config()
    fixes_dir = config.get("fixes_dir", "fixes")
    projects_list = config.get("projects", [])
    project_names = [p.get("name") if isinstance(p, dict) else p for p in projects_list]
    
    fixes_path = Path(fixes_dir)
    index_path = fixes_path / "00-indice.md"
    
    # Crear estructura si no existe
    fixes_path.mkdir(parents=True, exist_ok=True)
    if not index_path.exists():
        with open(index_path, "w", encoding="utf-8") as f:
            f.write("# Indice de fixes para Claude Code\n\n## Implementados\n\n## P0\n\n## P1\n\n## P2\n\n## P3\n")

    print(f"Escaneando carpeta de origen: {past_path}")
    yaml_files = list(past_path.glob("**/*.yaml")) + list(past_path.glob("**/*.yml"))
    md_files = list(past_path.glob("**/*.md"))
    
    # Excluir índices de origen
    yaml_files = [f for f in yaml_files if f.name != "00-indice.md"]
    md_files = [f for f in md_files if f.name != "00-indice.md"]
    
    all_files = yaml_files + md_files
    print(f"Se encontraron {len(all_files)} archivos de fix para importar.")
    
    imported_count = 0
    for file_path in all_files:
        print(f"\nProcesando: {file_path.name}...")
        
        # Determinar a qué proyecto pertenece
        project = "global"
        title = file_path.stem
        purpose = "Importado de versión pasada"
        
        if file_path.suffix in [".yaml", ".yml"]:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    fix_data = yaml.safe_load(f)
                    if fix_data:
                        title = fix_data.get("title", title)
                        meta = fix_data.get("meta", {})
                        purpose = meta.get("purpose", purpose)
                        affected = meta.get("affected_components", [])
                        if affected:
                            # Tomar el primer componente afectado
                            comp = affected[0]
                            if comp in project_names:
                                project = comp
            except Exception as e:
                print(f"  Advertencia: No se pudo parsear metadata de {file_path.name}: {e}")

        # Si el archivo original estaba en una subcarpeta que coincide con un proyecto, usar ese
        parent_name = file_path.parent.name
        if parent_name in project_names:
            project = parent_name
            
        # Carpeta destino
        dest_dir = fixes_path / project
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file_path = dest_dir / file_path.name
        
        # Copiar archivo
        try:
            shutil.copy2(file_path, dest_file_path)
            print(f"  Copiado a: {dest_file_path.resolve().relative_to(Path.cwd().resolve())}")
            
            # Si es YAML, asegurar que su estado sea Resuelto
            if dest_file_path.suffix in [".yaml", ".yml"]:
                update_yaml_status_resolved(dest_file_path)
                
            # Registrar en el índice
            yaml_rel_path = dest_file_path.resolve().relative_to(fixes_path.resolve())
            add_to_index_implemented(index_path, str(yaml_rel_path), title, purpose)
            imported_count += 1
        except Exception as e:
            print(f"  Error al copiar/indexar {file_path.name}: {e}")

    print(f"\nImportación completada. Se importaron {imported_count} de {len(all_files)} fixes exitosamente.")

if __name__ == "__main__":
    main()
