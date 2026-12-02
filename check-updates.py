#!/usr/bin/env python3
"""Verifica si hay una nueva versión de workflow-agents (Skills-Fixes), muestra qué hay de nuevo
y ofrece instalar la actualización en el proyecto actual.

Solo usa la librería estándar de Python 3.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path


CACHE_TTL_SECONDS = 24 * 3600


def parse_semver(version_str):
    """Convierte '1.5.0' en tupla comparable (1, 5, 0)."""
    if not version_str:
        return (0, 0, 0)
    nums = re.findall(r"\d+", str(version_str))
    parts = [int(n) for n in nums[:3]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def load_json(path):
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def find_installed_meta(ia_dir):
    meta_path = Path(ia_dir) / "shared" / "fixes" / ".installed-version.json"
    return meta_path, load_json(meta_path)


def github_raw_releases_url(repo_url, branch="main"):
    if not repo_url:
        return None
    m = re.match(r"^git@github\.com:([^/]+/[^/]+?)(?:\.git)?$", repo_url.strip())
    if m:
        slug = m.group(1)
    else:
        m2 = re.match(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", repo_url.strip())
        if not m2:
            return None
        slug = m2.group(1)
    return f"https://raw.githubusercontent.com/{slug}/{branch}/releases.json"


def fetch_remote_releases(url, timeout=8):
    headers = {"User-Agent": "workflow-agents-check-updates/1.0"}
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_releases_catalog(args, meta):
    """Obtiene releases.json desde archivo explícito, copia local o GitHub remoto."""
    # 1. Archivo explícito
    if args.releases_file:
        data = load_json(args.releases_file)
        if not data:
            raise RuntimeError(f"No se pudo leer {args.releases_file}")
        return data, f"file:{args.releases_file}"

    # 2. Caché (solo si --cached y vigente)
    cache_path = Path(args.ia_dir) / "shared" / "fixes" / ".update-check-cache.json"
    if args.cached and cache_path.exists():
        cached = load_json(cache_path)
        if cached and (time.time() - cached.get("checked_at", 0) < args.cache_ttl):
            if cached.get("catalog"):
                return cached["catalog"], f"cache:{cached.get('source', 'unknown')}"

    catalog = None
    source = None

    # 3. Remoto (GitHub) si se pidió --remote o si el repo local no existe
    repo_url = args.repo_url or (meta or {}).get("source_repo") or ""
    branch = args.branch or "main"
    source_dir = args.source_dir or (meta or {}).get("source_dir") or ""

    if source_dir and not args.remote_only:
        local_rel = Path(source_dir) / "releases.json"
        if args.git_fetch and (Path(source_dir) / ".git").exists():
            subprocess.run(
                ["git", "-C", str(source_dir), "fetch", "--quiet", "origin", branch],
                capture_output=True, timeout=15,
            )
            # Leer releases.json desde origin/<branch> si existe
            res = subprocess.run(
                ["git", "-C", str(source_dir), "show", f"origin/{branch}:releases.json"],
                capture_output=True, text=True, timeout=10,
            )
            if res.returncode == 0 and res.stdout.strip():
                try:
                    catalog = json.loads(res.stdout)
                    source = f"git:origin/{branch}"
                except Exception:
                    catalog = None

        if catalog is None and local_rel.exists():
            catalog = load_json(local_rel)
            source = f"local:{local_rel}"

    # 4. Fallback/comprobación vía GitHub HTTPS si aún no tenemos catálogo o se forzó --remote-only
    if catalog is None or args.remote_only:
        raw_url = github_raw_releases_url(repo_url, branch=branch)
        if raw_url:
            try:
                catalog = fetch_remote_releases(raw_url)
                source = raw_url
            except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as e:
                if catalog is None:
                    raise RuntimeError(f"No se pudo consultar {raw_url}: {e}") from None

    # 5. Último recurso: releases.json junto a este script
    if catalog is None:
        sibling = Path(__file__).resolve().parent / "releases.json"
        if sibling.exists():
            catalog = load_json(sibling)
            source = f"local:{sibling}"

    if catalog is None:
        raise RuntimeError("No se encontró ningún catálogo releases.json (local ni remoto).")

    # Guardar caché
    if cache_path.parent.exists():
        try:
            cache_path.write_text(
                json.dumps({"checked_at": time.time(), "source": source, "catalog": catalog}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    return catalog, source


def collect_new_releases(catalog, installed_version):
    inst = parse_semver(installed_version)
    newer = []
    for rel in catalog.get("releases") or []:
        if parse_semver(rel.get("version")) > inst:
            newer.append(rel)
    newer.sort(key=lambda r: parse_semver(r.get("version")), reverse=True)
    return newer


def format_update_report(installed_version, latest_version, new_releases, update_cmd):
    lines = [
        "==================================================",
        f"NUEVA VERSIÓN DISPONIBLE DE WORKFLOW-AGENTS: v{latest_version}",
        f"Versión instalada en este proyecto:          v{installed_version}",
        "==================================================",
        "",
        "Qué hay de nuevo:",
    ]
    for rel in new_releases:
        v = rel.get("version", "?")
        dt = rel.get("date", "")
        title = rel.get("title", "")
        breaking = " [BREAKING]" if rel.get("breaking") else ""
        lines.append(f"\n• v{v} ({dt}) — {title}{breaking}")
        for h in rel.get("highlights") or []:
            lines.append(f"    - {h}")
        if rel.get("migration_notes"):
            lines.append(f"    Nota de migración: {rel['migration_notes']}")
    lines.append("")
    if update_cmd:
        lines.append(f"Comando para actualizar:\n  {update_cmd}")
    return "\n".join(lines)


def build_update_command(meta, source_dir_override=""):
    source_dir = source_dir_override or (meta or {}).get("source_dir") or ""
    agent_dir = (meta or {}).get("agent_dir") or ".agents"
    ia_dir = (meta or {}).get("ia_dir") or ".ia"
    if source_dir:
        installer = Path(source_dir) / "packages" / "fixes" / "install.js"
        return f"node {installer} {agent_dir} {ia_dir}"
    return f"node packages/fixes/install.js {agent_dir} {ia_dir}"


def run_update(meta, source_dir_override="", git_pull=False):
    source_dir = source_dir_override or (meta or {}).get("source_dir") or str(Path(__file__).resolve().parent)
    installer = Path(source_dir) / "packages" / "fixes" / "install.js"
    if not installer.exists():
        sys.exit(f"[ERROR] No se encontró el instalador en: {installer}")

    if git_pull and (Path(source_dir) / ".git").exists():
        print(f"[INFO] Actualizando repositorio origen en {source_dir}...")
        res = subprocess.run(["git", "-C", str(source_dir), "pull", "--ff-only"])
        if res.returncode != 0:
            sys.exit("[ERROR] No se pudo hacer git pull --ff-only en el repositorio origen (revisa cambios locales).")

    agent_dir = (meta or {}).get("agent_dir") or ".agents"
    ia_dir = (meta or {}).get("ia_dir") or ".ia"
    cmd = ["node", str(installer), agent_dir, ia_dir]
    print(f"[INFO] Ejecutando: {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        sys.exit(res.returncode)
    print(f"[OK] Actualización completada el {datetime.now().isoformat(timespec='seconds')}.")


def main():
    parser = argparse.ArgumentParser(
        description="Verifica actualizaciones de workflow-agents, muestra qué hay de nuevo y ofrece instalarlas."
    )
    parser.add_argument("--ia-dir", default=".ia", help="Carpeta de IA del proyecto (default .ia).")
    parser.add_argument("--source-dir", default="", help="Ruta local al repositorio workflow-agents.")
    parser.add_argument("--repo-url", default="", help="URL del repo GitHub (si no hay copia local).")
    parser.add_argument("--branch", default="main", help="Rama donde consultar releases.json (default main).")
    parser.add_argument("--releases-file", default="", help="Ruta directa a un archivo releases.json.")
    parser.add_argument("--cached", action="store_true", help="Usa caché de 24h para no consultar red en cada ejecución.")
    parser.add_argument("--cache-ttl", type=int, default=CACHE_TTL_SECONDS, help="Duración del caché en segundos.")
    parser.add_argument("--git-fetch", action="store_true", help="Ejecuta git fetch en source_dir antes de comparar.")
    parser.add_argument("--remote-only", action="store_true", help="Consulta siempre GitHub raw en vez de copia local.")
    parser.add_argument("--quiet", action="store_true", help="No imprime nada si ya está actualizado.")
    parser.add_argument("--json", action="store_true", help="Salida estructurada en JSON.")
    parser.add_argument("--apply", action="store_true", help="Pregunta si deseas instalar la nueva versión y ejecuta install.js.")
    parser.add_argument("--git-pull", action="store_true", help="Con --apply, ejecuta git pull --ff-only en source_dir primero.")
    parser.add_argument("--yes", action="store_true", help="Con --apply, instala sin pedir confirmación interactiva.")
    parser.add_argument("--no-fail", action="store_true", help="Siempre sale con código 0 aunque haya actualización.")
    args = parser.parse_args()

    meta_path, meta = find_installed_meta(args.ia_dir)
    installed_version = (meta or {}).get("version") or "0.0.0"

    try:
        catalog, source = load_releases_catalog(args, meta)
    except RuntimeError as e:
        if args.quiet:
            return
        if args.json:
            print(json.dumps({"status": "error", "error": str(e)}, ensure_ascii=False))
            sys.exit(0 if args.no_fail else 1)
        sys.exit(f"[ERROR] {e}")

    latest_version = catalog.get("latest") or "0.0.0"
    new_releases = collect_new_releases(catalog, installed_version)
    has_update = parse_semver(latest_version) > parse_semver(installed_version)
    update_cmd = build_update_command(meta, source_dir_override=args.source_dir)

    if args.json:
        print(json.dumps({
            "status": "update_available" if has_update else "up_to_date",
            "installed_version": installed_version,
            "latest_version": latest_version,
            "has_meta": meta is not None,
            "meta_path": str(meta_path),
            "source": source,
            "new_releases": new_releases,
            "update_command": update_cmd,
        }, ensure_ascii=False, indent=2))
        if has_update and not args.no_fail and not args.apply:
            sys.exit(10)
        return

    if not has_update:
        if not args.quiet:
            print(f"[OK] workflow-agents está actualizado (v{installed_version}).")
        return

    print(format_update_report(installed_version, latest_version, new_releases, update_cmd))

    if args.apply:
        if args.yes:
            confirm = True
        else:
            try:
                ans = input(f"\n¿Quieres instalar la versión v{latest_version} ahora? [s/N]: ").strip().lower()
            except EOFError:
                ans = "n"
            confirm = ans in ("s", "si", "sí", "y", "yes")
        if confirm:
            run_update(meta, source_dir_override=args.source_dir, git_pull=args.git_pull)
        else:
            print("Actualización cancelada. Puedes instalarla luego con el comando mostrado arriba.")
        return

    if not args.no_fail:
        sys.exit(10)


if __name__ == "__main__":
    main()
