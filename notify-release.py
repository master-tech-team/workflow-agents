#!/usr/bin/env python3
"""Registro de instaladores y anunciador de nuevas versiones de workflow-agents.

Solo usa la librería estándar de Python 3 (sin dependencias externas).
Permite al mantenedor:
  - list             : ver quién instaló los agentes, en qué proyecto y en qué versión está.
  - register         : registrar o actualizar manualmente un instalador/proyecto.
  - sync-subscribers : sincronizar suscriptores que enviaron /subscribe o /unsubscribe al bot de Telegram.
  - announce         : notificar por Telegram y/o correo SMTP a quienes tengan versión anterior,
                       mostrando exactamente qué hay de nuevo desde su versión instalada y cómo actualizar.
"""
import argparse
import hashlib
import html
import json
import os
import re
import smtplib
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path


DEFAULT_REGISTRY = Path(__file__).resolve().parent / ".workflow-agents-registry.json"
DEFAULT_RELEASES = Path(__file__).resolve().parent / "releases.json"


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def parse_semver(version_str):
    if not version_str:
        return (0, 0, 0)
    nums = re.findall(r"\d+", str(version_str))
    parts = [int(n) for n in nums[:3]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def load_env_file(path):
    p = Path(path)
    if not p.exists():
        sys.exit(f"[ERROR] No existe el archivo de entorno: {path}")
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def load_registry(path):
    p = Path(path)
    if not p.exists():
        return {"schema_version": 1, "updated_at": now_iso(), "installations": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data.get("installations"), list):
            data["installations"] = []
        return data
    except Exception as e:
        sys.exit(f"[ERROR] No se pudo leer el registro {p}: {e}")


def save_registry(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = now_iso()
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def load_releases(path):
    p = Path(path)
    if not p.exists():
        sys.exit(f"[ERROR] No se encontró releases.json en {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def make_install_id(email, telegram_chat_id, project_name, name):
    seed = f"{(email or '').lower()}|{telegram_chat_id or ''}|{(project_name or '').lower()}|{(name or '').lower()}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def upsert_installation(registry, entry):
    installs = registry.setdefault("installations", [])
    eid = entry.get("id") or make_install_id(
        entry.get("email"), entry.get("telegram_chat_id"), entry.get("project_name"), entry.get("name")
    )
    entry["id"] = eid

    match = None
    for item in installs:
        if item.get("id") == eid:
            match = item
            break
        if entry.get("telegram_chat_id") and item.get("telegram_chat_id") == entry.get("telegram_chat_id"):
            if (item.get("project_name") or "").lower() == (entry.get("project_name") or "").lower():
                match = item
                break
        if entry.get("email") and item.get("email") == entry.get("email"):
            if (item.get("project_name") or "").lower() == (entry.get("project_name") or "").lower():
                match = item
                break

    if match is not None:
        for k, v in entry.items():
            if v is not None and v != "":
                match[k] = v
        match["updated_at"] = now_iso()
        return match, False

    entry.setdefault("installed_at", now_iso())
    entry["updated_at"] = now_iso()
    entry.setdefault("notifications_enabled", True)
    installs.append(entry)
    return entry, True


def collect_releases_since(catalog, installed_version, target_version):
    inst = parse_semver(installed_version)
    targ = parse_semver(target_version)
    out = []
    for rel in catalog.get("releases") or []:
        rv = parse_semver(rel.get("version"))
        if inst < rv <= targ:
            out.append(rel)
    out.sort(key=lambda r: parse_semver(r.get("version")), reverse=True)
    if not out:
        for rel in catalog.get("releases") or []:
            if rel.get("version") == target_version:
                out.append(rel)
                break
    return out


def tg_call(token, method, payload=None, http_timeout=25):
    url = f"https://api.telegram.org/bot{token}/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload or {}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=http_timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as e:
        raise RuntimeError(str(e).replace(token, "***REDACTED***")) from None
    if not body.get("ok"):
        raise RuntimeError(str(body.get("description", body)).replace(token, "***REDACTED***"))
    return body.get("result")


def build_telegram_announcement(target_version, releases_delta, install_entry, repo_url):
    agent_dir = install_entry.get("agent_dir") or ".agents"
    ia_dir = install_entry.get("ia_dir") or ".ia"
    inst_ver = install_entry.get("installed_version") or "0.0.0"
    proj = install_entry.get("project_name") or "tu proyecto"

    lines = [
        f"🆕 <b>Nueva versión de workflow-agents: v{html.escape(target_version)}</b>",
        f"Proyecto: <code>{html.escape(proj)}</code> (actual: v{html.escape(inst_ver)})",
        "",
        "<b>Qué hay de nuevo:</b>",
    ]
    for rel in releases_delta:
        v = html.escape(str(rel.get("version", "")))
        title = html.escape(str(rel.get("title", "")))
        lines.append(f"\n• <b>v{v}</b> — {title}")
        for h in rel.get("highlights") or []:
            lines.append(f"  - {html.escape(str(h))}")
        if rel.get("migration_notes"):
            lines.append(f"  <i>Nota: {html.escape(str(rel['migration_notes']))}</i>")

    lines.append("")
    lines.append("<b>¿Quieres instalar esta versión?</b>")
    lines.append(
        "Desde la raíz de tu proyecto ejecuta:\n"
        f"<code>git -C &lt;ruta-workflow-agents&gt; pull --ff-only &amp;&amp; "
        f"node &lt;ruta-workflow-agents&gt;/packages/fixes/install.js {html.escape(agent_dir)} {html.escape(ia_dir)}</code>"
    )
    lines.append("O dentro de tu agente ejecuta: <code>/check-updates</code>")

    buttons = []
    if repo_url:
        buttons.append([{"text": "📄 Ver CHANGELOG en GitHub", "url": f"{repo_url.rstrip('/')}/blob/main/CHANGELOG.md"}])
    markup = {"inline_keyboard": buttons} if buttons else None
    return "\n".join(lines), markup


def build_email_announcement(target_version, releases_delta, install_entry, repo_url):
    agent_dir = install_entry.get("agent_dir") or ".agents"
    ia_dir = install_entry.get("ia_dir") or ".ia"
    inst_ver = install_entry.get("installed_version") or "0.0.0"
    proj = install_entry.get("project_name") or "tu proyecto"
    name = install_entry.get("name") or "equipo"

    plain_lines = [
        f"Hola {name},",
        "",
        f"Hay una nueva versión de workflow-agents (Skills-Fixes): v{target_version}.",
        f"Tu instalación registrada para '{proj}' está en v{inst_ver}.",
        "",
        "Qué hay de nuevo:",
    ]
    html_items = []
    for rel in releases_delta:
        v = rel.get("version", "")
        dt = rel.get("date", "")
        title = rel.get("title", "")
        plain_lines.append(f"\n* v{v} ({dt}) — {title}")
        lis = []
        for h in rel.get("highlights") or []:
            plain_lines.append(f"  - {h}")
            lis.append(f"<li>{html.escape(str(h))}</li>")
        mig = rel.get("migration_notes")
        if mig:
            plain_lines.append(f"  Nota: {mig}")
        mig_html = f"<p><em>Nota de migración: {html.escape(str(mig))}</em></p>" if mig else ""
        html_items.append(
            f"<h3>v{html.escape(str(v))} ({html.escape(str(dt))}) — {html.escape(str(title))}</h3>"
            f"<ul>{''.join(lis)}</ul>{mig_html}"
        )

    cmd = f"git -C <ruta-workflow-agents> pull --ff-only && node <ruta-workflow-agents>/packages/fixes/install.js {agent_dir} {ia_dir}"
    plain_lines.extend([
        "",
        "¿Quieres instalarla?",
        f"  {cmd}",
        "O ejecuta /check-updates dentro de tu agente.",
    ])
    if repo_url:
        plain_lines.append(f"\nChangelog completo: {repo_url.rstrip('/')}/blob/main/CHANGELOG.md")

    html_body = (
        '<!doctype html><html><body style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
        'font-size:14px;color:#1f2328;line-height:1.5;max-width:760px">'
        f"<p>Hola <strong>{html.escape(name)}</strong>,</p>"
        f"<p>Hay una nueva versión de <strong>workflow-agents</strong>: <code>v{html.escape(target_version)}</code> "
        f"(tu proyecto <code>{html.escape(proj)}</code> tiene registrada <code>v{html.escape(inst_ver)}</code>).</p>"
        f"{''.join(html_items)}"
        "<hr><p><strong>¿Quieres instalar esta versión?</strong> Ejecuta desde la raíz de tu proyecto:</p>"
        f'<pre style="background:#f6f8fa;padding:10px;border-radius:6px">{html.escape(cmd)}</pre>'
        "<p>También puedes pedirle a tu agente: <code>/check-updates</code>.</p>"
        + (f'<p><a href="{html.escape(repo_url.rstrip("/"))}/blob/main/CHANGELOG.md">Ver CHANGELOG completo</a></p>' if repo_url else "")
        + "</body></html>"
    )
    return "\n".join(plain_lines), html_body


def send_smtp_email(prefix, sender, from_name, to_addr, subject, plain_text, html_text):
    host = os.environ.get(f"{prefix}HOST", "")
    port = int(os.environ.get(f"{prefix}PORT", "587") or "587")
    user = os.environ.get(f"{prefix}USER", "")
    password = os.environ.get(f"{prefix}PASS", "") or os.environ.get(f"{prefix}PASSWORD", "")
    missing = [n for n, v in (("HOST", host), ("USER", user), ("PASS", password)) if not v]
    if missing:
        raise RuntimeError(f"Faltan variables SMTP: {', '.join(prefix + m for m in missing)}")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, sender)) if from_name else sender
    msg["To"] = to_addr
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg.set_content(plain_text)
    msg.add_alternative(html_text, subtype="html")

    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as s:
            s.login(user, password)
            s.send_message(msg, from_addr=sender, to_addrs=[to_addr])
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls(context=context)
            s.login(user, password)
            s.send_message(msg, from_addr=sender, to_addrs=[to_addr])


# ── Subcomandos ─────────────────────────────────────────────────────────────

def cmd_list(args):
    reg = load_registry(args.registry)
    catalog = load_releases(args.releases)
    latest = catalog.get("latest", "0.0.0")
    installs = reg.get("installations") or []

    rows = []
    for item in installs:
        ver = item.get("installed_version") or "0.0.0"
        outdated = parse_semver(ver) < parse_semver(latest)
        if args.outdated_only and not outdated:
            continue
        channels = []
        if item.get("telegram_chat_id"):
            channels.append("telegram")
        if item.get("email"):
            channels.append("email")
        rows.append({
            **item,
            "status": "desactualizado" if outdated else "al_día",
            "channels": channels,
        })

    if args.json:
        print(json.dumps({
            "latest_version": latest,
            "total": len(rows),
            "installations": rows,
        }, ensure_ascii=False, indent=2))
        return

    print(f"Última versión publicada: v{latest} | Registro: {args.registry}")
    if not rows:
        print("(No hay instalaciones registradas que coincidan con el filtro.)")
        return

    print(f"\n{'Usuario':<22} {'Proyecto':<22} {'Versión':<10} {'Estado':<15} {'Canales':<16} {'Actualizado'}")
    print("-" * 105)
    for r in rows:
        user = (r.get("name") or r.get("email") or r.get("telegram_username") or "?")[:21]
        proj = (r.get("project_name") or "-")[:21]
        ver = f"v{r.get('installed_version') or '?'}"
        st = r["status"] if r.get("notifications_enabled", True) else f"{r['status']} (mute)"
        ch = ",".join(r["channels"]) or "ninguno"
        upd = (r.get("updated_at") or "")[:10]
        print(f"{user:<22} {proj:<22} {ver:<10} {st:<15} {ch:<16} {upd}")


def cmd_register(args):
    reg = load_registry(args.registry)
    entry, created = upsert_installation(reg, {
        "name": args.name,
        "email": args.email or None,
        "telegram_chat_id": str(args.telegram_chat_id) if args.telegram_chat_id else None,
        "project_name": args.project,
        "installed_version": args.version,
        "agent_dir": args.agent_dir,
        "ia_dir": args.ia_dir,
        "notifications_enabled": not args.mute,
    })
    save_registry(args.registry, reg)
    verb = "Registrada" if created else "Actualizada"
    print(f"[OK] {verb} instalación {entry['id']}: {entry.get('name')} ({entry.get('project_name')}) v{entry.get('installed_version')}")


def cmd_sync_subscribers(args):
    if args.tg_env_file:
        load_env_file(args.tg_env_file)
    token = os.environ.get(f"{args.tg_prefix}BOT_TOKEN", "").strip()
    if not token:
        sys.exit(f"[ERROR] Falta {args.tg_prefix}BOT_TOKEN.")

    reg = load_registry(args.registry)
    offset_file = Path(args.offset_file)
    offset = 0
    if offset_file.exists():
        try:
            offset = int(offset_file.read_text(encoding="utf-8").strip())
        except Exception:
            offset = 0

    updates = tg_call(token, "getUpdates", {"offset": offset, "timeout": args.timeout, "limit": 100})
    added = 0
    updated = 0
    unsubscribed = 0

    for upd in updates or []:
        offset = upd["update_id"] + 1
        msg = upd.get("message") or {}
        text = (msg.get("text") or "").strip()
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        if not text or not chat.get("id"):
            continue
        cid = str(chat["id"])
        full_name = " ".join(p for p in [sender.get("first_name"), sender.get("last_name")] if p).strip() or sender.get("username") or cid
        username = sender.get("username") or ""

        if text.lower().startswith("/subscribe"):
            parts = text.split()
            project = parts[1] if len(parts) >= 2 else "general"
            version = parts[2].lstrip("v") if len(parts) >= 3 else "0.0.0"
            _, created = upsert_installation(reg, {
                "name": full_name,
                "telegram_username": username,
                "telegram_chat_id": cid,
                "project_name": project,
                "installed_version": version,
                "notifications_enabled": True,
            })
            if created:
                added += 1
            else:
                updated += 1
            tg_call(token, "sendMessage", {
                "chat_id": cid,
                "parse_mode": "HTML",
                "text": (
                    f"✅ <b>Suscripción registrada</b>\n"
                    f"Proyecto: <code>{html.escape(project)}</code>\n"
                    f"Te avisaremos aquí cuando haya nuevas versiones de <code>workflow-agents</code> "
                    f"con el resumen de novedades.\n\n<i>Usa /unsubscribe para darte de baja.</i>"
                ),
            })
        elif text.lower().startswith("/unsubscribe"):
            for item in reg.get("installations") or []:
                if str(item.get("telegram_chat_id", "")) == cid:
                    item["notifications_enabled"] = False
                    item["updated_at"] = now_iso()
                    unsubscribed += 1
            tg_call(token, "sendMessage", {
                "chat_id": cid,
                "text": "🔕 Suscripción pausada. Usa /subscribe si deseas volver a recibir avisos.",
            })

    save_registry(args.registry, reg)
    offset_file.parent.mkdir(parents=True, exist_ok=True)
    offset_file.write_text(str(offset), encoding="utf-8")
    print(f"[OK] Sincronización completada: +{added} nuevos, {updated} actualizados, {unsubscribed} bajas.")


def cmd_announce(args):
    if args.tg_env_file:
        load_env_file(args.tg_env_file)
    if args.smtp_env_file:
        load_env_file(args.smtp_env_file)

    reg = load_registry(args.registry)
    catalog = load_releases(args.releases)
    target_version = args.version or catalog.get("latest")
    repo_url = catalog.get("repository", "")

    if not target_version:
        sys.exit("[ERROR] No se pudo determinar la versión objetivo.")

    tg_token = os.environ.get(f"{args.tg_prefix}BOT_TOKEN", "").strip()
    want_tg = args.channel in ("telegram", "both")
    want_email = args.channel in ("email", "both")

    if want_tg and not tg_token and not args.dry_run:
        if args.channel == "telegram":
            sys.exit(f"[ERROR] Falta {args.tg_prefix}BOT_TOKEN para anunciar por Telegram.")
        want_tg = False

    if want_email and not args.email_from and not args.dry_run:
        if args.channel == "email":
            sys.exit("[ERROR] Falta --email-from para anunciar por correo.")
        want_email = False

    targets = []
    for item in reg.get("installations") or []:
        if not item.get("notifications_enabled", True):
            continue
        inst_ver = item.get("installed_version") or "0.0.0"
        if not args.all and parse_semver(inst_ver) >= parse_semver(target_version):
            continue
        targets.append(item)

    if not targets:
        print(f"[INFO] Todos los instaladores registrados ya están en v{target_version} (o no hay suscriptores activos).")
        return

    sent_count = 0
    errors = []

    for item in targets:
        delta = collect_releases_since(catalog, item.get("installed_version"), target_version)
        who = item.get("name") or item.get("email") or item.get("telegram_chat_id") or item.get("id")
        proj = item.get("project_name") or "general"

        # Telegram
        if want_tg and item.get("telegram_chat_id"):
            tg_html, markup = build_telegram_announcement(target_version, delta, item, repo_url)
            if args.dry_run:
                print(f"[DRY-RUN][Telegram] -> {who} (chat_id={item['telegram_chat_id']}, proyecto={proj}, v{item.get('installed_version')} -> v{target_version})")
            else:
                try:
                    payload = {
                        "chat_id": item["telegram_chat_id"],
                        "text": tg_html,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    }
                    if markup:
                        payload["reply_markup"] = markup
                    tg_call(tg_token, "sendMessage", payload)
                    sent_count += 1
                    print(f"[OK][Telegram] Notificado {who} ({proj})")
                except Exception as e:
                    errors.append(f"Telegram {who}: {e}")

        # Email
        if want_email and item.get("email"):
            plain, html_body = build_email_announcement(target_version, delta, item, repo_url)
            subject = f"[workflow-agents] Nueva versión v{target_version} disponible — qué hay de nuevo"
            if args.dry_run:
                print(f"[DRY-RUN][Email]    -> {who} <{item['email']}> (proyecto={proj}, v{item.get('installed_version')} -> v{target_version})")
            else:
                try:
                    send_smtp_email(
                        args.smtp_prefix,
                        args.email_from,
                        args.email_from_name,
                        item["email"],
                        subject,
                        plain,
                        html_body,
                    )
                    sent_count += 1
                    print(f"[OK][Email]    Notificado {who} <{item['email']}> ({proj})")
                except Exception as e:
                    errors.append(f"Email {who}: {e}")

    if args.dry_run:
        print(f"\n[DRY-RUN] Total destinatarios elegibles: {len(targets)}. No se envió nada.")
        return

    print(f"\n[RESUMEN] Notificaciones enviadas: {sent_count} | Errores: {len(errors)}")
    for err in errors:
        print(f"  [ERROR] {err}", file=sys.stderr)
    if errors and sent_count == 0:
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Registro de instaladores y anunciador de nuevas versiones de workflow-agents."
    )
    parser.add_argument(
        "--registry",
        default=os.environ.get("WORKFLOW_AGENTS_REGISTRY") or str(DEFAULT_REGISTRY),
        help="Ruta al archivo JSON de registro de instaladores.",
    )
    parser.add_argument("--releases", default=str(DEFAULT_RELEASES), help="Ruta a releases.json.")
    sub = parser.add_subparsers(dest="command", required=True)

    # list
    p_list = sub.add_parser("list", help="Lista quién tiene instalados los agentes y su versión.")
    p_list.add_argument("--outdated-only", action="store_true", help="Muestra solo instalaciones desactualizadas.")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    # register
    p_reg = sub.add_parser("register", help="Registra o actualiza una instalación manualmente.")
    p_reg.add_argument("--name", required=True)
    p_reg.add_argument("--email", default="")
    p_reg.add_argument("--telegram-chat-id", default="")
    p_reg.add_argument("--project", required=True)
    p_reg.add_argument("--version", required=True)
    p_reg.add_argument("--agent-dir", default=".agents")
    p_reg.add_argument("--ia-dir", default=".ia")
    p_reg.add_argument("--mute", action="store_true", help="Registrar sin activar avisos.")
    p_reg.set_defaults(func=cmd_register)

    # sync-subscribers
    p_sync = sub.add_parser("sync-subscribers", help="Registra suscriptores que escribieron /subscribe al bot de Telegram.")
    p_sync.add_argument("--tg-env-file", default="", help="Archivo .env con TELEGRAM_BOT_TOKEN.")
    p_sync.add_argument("--tg-prefix", default="TELEGRAM_")
    p_sync.add_argument("--offset-file", default=".telegram-offset.subscribers")
    p_sync.add_argument("--timeout", type=int, default=5, help="Segundos de polling.")
    p_sync.set_defaults(func=cmd_sync_subscribers)

    # announce
    p_ann = sub.add_parser("announce", help="Notifica una nueva versión con qué hay de nuevo a los instaladores.")
    p_ann.add_argument("--version", default="", help="Versión a anunciar (default: latest de releases.json).")
    p_ann.add_argument("--channel", choices=["telegram", "email", "both"], default="both")
    p_ann.add_argument("--all", action="store_true", help="Notificar a todos (no solo a los desactualizados).")
    p_ann.add_argument("--tg-env-file", default="", help="Archivo .env con TELEGRAM_BOT_TOKEN.")
    p_ann.add_argument("--tg-prefix", default="TELEGRAM_")
    p_ann.add_argument("--smtp-env-file", default="", help="Archivo .env con credenciales SMTP.")
    p_ann.add_argument("--smtp-prefix", default="SMTP_")
    p_ann.add_argument("--email-from", default="", help="Remitente verificado SMTP.")
    p_ann.add_argument("--email-from-name", default="workflow-agents", help="Nombre visible del remitente.")
    p_ann.add_argument("--dry-run", action="store_true", help="Muestra a quién se notificaría sin enviar.")
    p_ann.set_defaults(func=cmd_announce)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
