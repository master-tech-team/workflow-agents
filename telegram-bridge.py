#!/usr/bin/env python3
"""Puente remoto vía Telegram Bot para implementaciones de workflow-agents.

Solo usa la librería estándar de Python 3 (sin dependencias externas).
Permite:
  - setup  : validar el token del bot y detectar tu chat_id autorizado.
  - notify : enviar avisos (presupuesto agotado, bloqueos, listo para release).
             Con --action redeploy (despliegue fallido) el daemon adjunta
             [🛠 Corregir y relanzar] / [⏸ Lo reviso en la compu].
  - ask    : solicitar una decisión con botones interactivos o texto libre.
  - daemon : escucha compartida por token. Comandos: /help (con sugerencias), /projects,
             /new <proyecto> <nombre> <descripción> (planifica vía /generate-implementation),
             /run <proyecto> <nombre>, /take <proyecto> <nombre>, /status, /pause, /resume, /stop.
  - session: marcadores de sesión local y canal de control (`control: remote|local`).
  - watch  : orquestador local que ejecuta sesiones CLI de /apply-implementation,
             responde decisiones sin timeouts cortos y permite aprobar nuevas
             sesiones desde Telegram al agotarse el presupuesto.

Seguridad:
  - Fail-closed: exige TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID (o ALLOWED_CHAT_IDS).
  - Ignora estrictamente cualquier mensaje o callback de chats no autorizados.
  - Nunca imprime tokens ni secretos; redacta el token ante errores de red.
  - Para release a producción exige allow_remote_release=true y confirmación
    textual exacta ("LIBERAR <nombre>"), nunca un solo botón.
  - Corregir y relanzar un despliegue fallido (código ya integrado) también exige
    allow_remote_release=true, respeta max_redeploy_attempts y no lanza dos
    correcciones a la vez; el agente pide otra confirmación (diff + causa) antes
    de integrar y subir la corrección.
  - /new y /run solo aceptan un NOMBRE de proyecto conocido (nunca rutas), validan slug,
    longitud, rama base y árbol limpio, exigen allow_remote_create (fail-closed) para /new,
    lanzan el agente sin shell (la descripción viaja en un archivo 0600 del runtime dir) y
    permiten una sola sesión por árbol de trabajo. Las implementaciones con control local
    no se lanzan ni liberan desde Telegram (transferencia explícita con /take).
"""
import argparse
import getpass
import hashlib
import html
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    import fcntl as _fcntl
except Exception:
    _fcntl = None

try:
    import yaml as _pyyaml
except Exception:
    _pyyaml = None


MAX_TG_LEN = 3900
LEVEL_ICONS = {
    "info": "ℹ️",
    "warn": "⚠️",
    "error": "🚨",
    "budget": "🔋",
    "decision": "⏸️",
    "release": "🚀",
    "success": "✅",
}


# Directorios donde suelen instalarse los CLIs de agentes (claude, codex, gemini...).
# Los procesos en segundo plano (daemon, launchd, caffeinate) heredan un PATH mínimo
# que no incluye ~/.local/bin ni Homebrew, y el lanzamiento fallaba con
# "[Errno 2] No such file or directory: 'claude'".
EXTRA_BIN_DIRS = [
    "~/.local/bin",
    "~/.claude/local",
    "~/.npm-global/bin",
    "~/.bun/bin",
    "~/.volta/bin",
    "~/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
]


def agent_env():
    """Entorno del proceso hijo con PATH ampliado (git, gh, node, claude…)."""
    env = dict(os.environ)
    parts = [x for x in env.get("PATH", "").split(os.pathsep) if x]
    for d in EXTRA_BIN_DIRS:
        d = os.path.expanduser(d)
        if os.path.isdir(d) and d not in parts:
            parts.append(d)
    env["PATH"] = os.pathsep.join(parts)
    # `claude -p` corta las tareas en segundo plano (subagentes) 10 min después del último
    # turno: un fix L que tarda más quedaba a medias y la sesión moría sin avisar (1.7.1).
    env.setdefault("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS", "0")
    return env


def resolve_executable(name):
    """Ruta absoluta de un ejecutable buscando en PATH ampliado; None si no existe."""
    if not name:
        return None
    if os.sep in name:
        path = os.path.expanduser(name)
        return path if os.path.isfile(path) and os.access(path, os.X_OK) else None
    found = shutil.which(name, path=agent_env()["PATH"])
    if found:
        return found
    # Instalación de la extensión de VS Code (binario nativo empaquetado).
    if name == "claude":
        import glob
        cands = sorted(glob.glob(os.path.expanduser(
            "~/.vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude")))
        for c in reversed(cands):
            if os.access(c, os.X_OK):
                return c
    return None


def agent_argv(cmd_str):
    """Divide la plantilla de agent_command y resuelve el ejecutable a ruta absoluta."""
    argv = shlex.split(cmd_str)
    if argv:
        resolved = resolve_executable(argv[0])
        if resolved:
            argv[0] = resolved
    return argv



def absolutize_agent_command(cmd):
    """Reescribe el primer token de agent_command con la ruta absoluta del ejecutable
    (si se encuentra), para que el daemon lo lance aunque su PATH sea mínimo."""
    if not cmd:
        return cmd
    stripped = cmd.lstrip()
    try:
        first = shlex.split(stripped)[0]
    except (ValueError, IndexError):
        return cmd
    if os.sep in first:
        return cmd
    resolved = resolve_executable(first)
    if not resolved or not stripped.startswith(first):
        return cmd
    return shlex.quote(resolved) + stripped[len(first):]

def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def load_env_file(path):
    """Carga KEY=VALUE desde un archivo .env sin sobrescribir variables existentes."""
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


NETWORK_RETRIES = 2            # reintentos ante errores de red pasajeros (1.7.2)
NETWORK_RETRY_DELAY_SEC = 1.5


class TransientTelegramError(RuntimeError):
    """Error de red o HTTP 5xx de Telegram que vale la pena reintentar."""


def redact(text, token):
    if token and text:
        return str(text).replace(token, "***REDACTED***")
    return str(text)


def truncate_text(text, limit=MAX_TG_LEN):
    if len(text) <= limit:
        return text
    return text[: limit - 24] + "\n\n[…mensaje truncado]"


def is_safe_http_url(url):
    if not url:
        return False
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def detect_github_branch_url(branch=None):
    """Construye enlace HTTPS de GitHub a la rama actual si origin apunta a GitHub."""
    try:
        remote = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            capture_output=True, text=True, check=True, timeout=5,
        ).stdout.strip()
    except Exception:
        return None

    m = re.match(r"^git@github\.com:([^/]+/[^/]+?)(?:\.git)?$", remote)
    if m:
        base = f"https://github.com/{m.group(1)}"
    else:
        m2 = re.match(r"^https?://github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", remote)
        if not m2:
            return None
        base = f"https://github.com/{m2.group(1)}"

    if not branch:
        try:
            branch = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True, text=True, check=True, timeout=5,
            ).stdout.strip()
        except Exception:
            branch = None
    if branch and branch != "HEAD":
        return f"{base}/tree/{urllib.parse.quote(branch, safe='/')}"
    return base


class TelegramClient:
    """Cliente mínimo de Telegram Bot API usando únicamente urllib."""

    def __init__(self, token, state_file=None):
        self.token = token
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.state_file = Path(state_file) if state_file else (resolve_runtime_dir(token) / "offset")

    def call(self, method, payload=None, http_timeout=35):
        """Llama a la API; reintenta errores de red pasajeros y HTTP 5xx (1.7.2).

        getUpdates no se reintenta aquí: el bucle del daemon/ask ya lo hace. Un reintento de
        sendMessage puede duplicar un mensaje si Telegram lo recibió antes del corte; se prefiere
        a perderlo.
        """
        attempts = 1 if method == "getUpdates" else NETWORK_RETRIES + 1
        for attempt in range(1, attempts + 1):
            try:
                return self._call_once(method, payload, http_timeout)
            except TransientTelegramError:
                if attempt >= attempts:
                    raise
                time.sleep(NETWORK_RETRY_DELAY_SEC * attempt)

    def _call_once(self, method, payload, http_timeout):
        url = f"{self.base_url}/{method}"
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=http_timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                body = json.loads(raw)
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            exc = TransientTelegramError if e.code >= 500 else RuntimeError
            raise exc(
                f"Telegram API HTTP {e.code} en {method}: {redact(err_body or e.reason, self.token)}"
            ) from None
        except urllib.error.URLError as e:
            raise TransientTelegramError(
                f"Error de red al contactar Telegram ({method}): {redact(e.reason, self.token)}"
            ) from None
        except (ConnectionError, TimeoutError) as e:
            # p. ej. [Errno 54] Connection reset by peer al leer la respuesta.
            raise TransientTelegramError(
                f"Error de red al contactar Telegram ({method}): {redact(e, self.token)}"
            ) from None
        except Exception as e:
            raise RuntimeError(
                f"Error inesperado en Telegram ({method}): {redact(e, self.token)}"
            ) from None

        if not body.get("ok"):
            raise RuntimeError(
                f"Telegram API rechazó {method}: {redact(body.get('description', body), self.token)}"
            )
        return body.get("result")

    def get_offset(self):
        try:
            if self.state_file.exists():
                val = self.state_file.read_text(encoding="utf-8").strip()
                return int(val)
        except Exception:
            pass
        return 0

    def save_offset(self, offset):
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(str(int(offset)), encoding="utf-8")
            try:
                os.chmod(self.state_file, 0o600)
            except OSError:
                pass
        except OSError:
            pass

    def flush_pending_updates(self):
        """Avanza el offset para no procesar mensajes antiguos previos a una nueva pregunta."""
        offset = self.get_offset()
        updates = self.call("getUpdates", {"offset": offset, "timeout": 0, "limit": 100}, http_timeout=15)
        if updates:
            new_offset = max(u["update_id"] for u in updates) + 1
            self.save_offset(new_offset)
            return new_offset
        return offset

    def send_message(self, chat_id, html_text, reply_markup=None):
        payload = {
            "chat_id": chat_id,
            "text": truncate_text(html_text),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return self.call("sendMessage", payload)

    def edit_message_text(self, chat_id, message_id, html_text, reply_markup=None):
        payload = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": truncate_text(html_text),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            return self.call("editMessageText", payload)
        except RuntimeError:
            return None

    def set_my_commands(self, commands):
        """Registra el menú de comandos del bot (best-effort; no falla el flujo)."""
        try:
            self.call("setMyCommands", {"commands": [
                {"command": c, "description": d[:256]} for c, d in commands
            ]})
            return True
        except RuntimeError:
            return False

    def answer_callback(self, callback_query_id, text=""):
        try:
            self.call("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text[:180]})
        except RuntimeError:
            pass


def parse_credentials(args, require_chat_id=True):
    if getattr(args, "env_file", ""):
        load_env_file(args.env_file)
    prefix = getattr(args, "env_prefix", "TELEGRAM_")
    token = os.environ.get(f"{prefix}BOT_TOKEN", "").strip()
    if not token:
        sys.exit(f"[ERROR] Falta la variable de entorno {prefix}BOT_TOKEN.")

    raw_ids = (
        os.environ.get(f"{prefix}ALLOWED_CHAT_IDS", "").strip()
        or os.environ.get(f"{prefix}CHAT_ID", "").strip()
    )
    chat_ids = [c.strip() for c in raw_ids.split(",") if c.strip()]
    if require_chat_id and not chat_ids:
        sys.exit(
            f"[ERROR] Falta {prefix}CHAT_ID (o {prefix}ALLOWED_CHAT_IDS). "
            f"Ejecuta 'telegram-bridge setup' para obtener tu chat_id."
        )
    return token, chat_ids


def format_message(level, title, body, footer=None):
    icon = LEVEL_ICONS.get(level, "ℹ️")
    parts = [f"{icon} <b>{html.escape(title)}</b>"]
    if body:
        parts.append(html.escape(body))
    if footer:
        parts.append(f"<i>{html.escape(footer)}</i>")
    return "\n\n".join(parts)


def parse_option_specs(option_specs):
    """Parsea opciones con formato 'clave:Etiqueta' o 'Etiqueta'."""
    parsed = []
    for idx, raw in enumerate(option_specs or [], start=1):
        if ":" in raw:
            key, label = raw.split(":", 1)
            key = key.strip()
            label = label.strip() or key
        else:
            key = f"opt{idx}"
            label = raw.strip()
        # Telegram limita callback_data a 64 bytes; reservamos 10 bytes para req_id + ':'
        key = re.sub(r"[^a-zA-Z0-9._-]", "_", key)[:40] or f"opt{idx}"
        parsed.append((key, label))
    return parsed


def build_inline_keyboard(req_id, options, url=None, url_label="Ver en GitHub"):
    rows = []
    for key, label in options:
        rows.append([{"text": label[:60], "callback_data": f"{req_id}:{key}"}])
    if url and is_safe_http_url(url):
        rows.append([{"text": f"🔗 {url_label}", "url": url}])
    return {"inline_keyboard": rows} if rows else None


def poll_for_response(client, allowed_chat_ids, target_chat_id, req_id, options_map,
                      timeout_sec, on_status_cmd=None, expect_exact_text=None):
    """Espera una respuesta (botón con req_id o texto libre) solo de chats autorizados."""
    allowed_set = {str(c) for c in allowed_chat_ids}
    deadline = None if timeout_sec <= 0 else (time.monotonic() + timeout_sec)
    offset = client.get_offset()

    while True:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {"status": "timeout"}
            poll_timeout = min(25, max(1, int(remaining)))
        else:
            poll_timeout = 25

        try:
            updates = client.call(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": poll_timeout,
                    "allowed_updates": ["message", "callback_query"],
                },
                http_timeout=poll_timeout + 15,
            )
        except RuntimeError as e:
            print(f"[WARN] Reintentando polling Telegram: {e}", file=sys.stderr)
            time.sleep(3)
            continue

        for upd in updates or []:
            offset = upd["update_id"] + 1
            client.save_offset(offset)

            cb = upd.get("callback_query")
            if cb:
                chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
                if chat_id not in allowed_set:
                    client.answer_callback(cb["id"], "No autorizado.")
                    continue
                data = cb.get("data", "")
                if not data.startswith(f"{req_id}:"):
                    client.answer_callback(cb["id"], "Esta solicitud ya expiró o fue respondida.")
                    continue
                choice_key = data[len(req_id) + 1:]
                label = options_map.get(choice_key, choice_key)
                sender = cb.get("from", {})
                who = sender.get("username") or sender.get("first_name") or chat_id
                client.answer_callback(cb["id"], f"Seleccionado: {label[:80]}")
                return {
                    "status": "answered",
                    "mode": "button",
                    "choice": choice_key,
                    "label": label,
                    "text": label,
                    "chat_id": chat_id,
                    "answered_by": who,
                    "answered_at": now_iso(),
                }

            msg = upd.get("message")
            if msg:
                chat_id = str(msg.get("chat", {}).get("id", ""))
                if chat_id not in allowed_set:
                    continue
                text = (msg.get("text") or "").strip()
                if not text:
                    continue

                if text.lower() in ("/status", "status") and on_status_cmd:
                    client.send_message(chat_id, on_status_cmd())
                    continue

                if text.lower() in ("/pause", "pause", "pausar"):
                    sender = msg.get("from", {})
                    who = sender.get("username") or sender.get("first_name") or chat_id
                    return {
                        "status": "answered",
                        "mode": "command",
                        "choice": "pause",
                        "label": "Pausar",
                        "text": text,
                        "chat_id": chat_id,
                        "answered_by": who,
                        "answered_at": now_iso(),
                    }

                if expect_exact_text and text != expect_exact_text:
                    client.send_message(
                        chat_id,
                        format_message(
                            "warn",
                            "Confirmación no coincide",
                            f"Para confirmar escribe exactamente:\n{expect_exact_text}\n\n"
                            f"O pulsa el botón para cancelar/pausar.",
                        ),
                    )
                    continue

                sender = msg.get("from", {})
                who = sender.get("username") or sender.get("first_name") or chat_id
                # Si el usuario escribió la clave exacta de una opción (ej. "A"), mapearla
                matched_key = None
                for k in options_map:
                    if text.lower() == k.lower():
                        matched_key = k
                        break
                client.send_message(chat_id, f"👍 Recibido: <code>{html.escape(text[:200])}</code>")
                return {
                    "status": "answered",
                    "mode": "text",
                    "choice": matched_key or "custom",
                    "label": options_map.get(matched_key, text) if matched_key else text,
                    "text": text,
                    "chat_id": chat_id,
                    "answered_by": who,
                    "answered_at": now_iso(),
                }


# ── Comandos CLI básicos ────────────────────────────────────────────────────

def cmd_setup(args):
    token, existing_ids = parse_credentials(args, require_chat_id=False)
    client = TelegramClient(token, state_file=args.state_file)
    me = client.call("getMe")
    bot_user = me.get("username", "desconocido")
    print(f"[OK] Bot conectado: @{bot_user} (id={me.get('id')})")

    if existing_ids and not args.discover:
        print(f"[OK] CHAT_ID configurado: {', '.join(existing_ids)}")
        if args.send_test:
            for cid in existing_ids:
                client.send_message(
                    cid,
                    format_message(
                        "success",
                        "Conexión verificada",
                        "Tu bot de workflow-agents está listo para enviarte decisiones y alertas de presupuesto.",
                    ),
                )
            print("[OK] Mensaje de prueba enviado.")
        return

    print(
        f"\nAbre Telegram, busca @{bot_user} y envíale cualquier mensaje (ej. /start).\n"
        f"Esperando mensaje durante {args.timeout}s..."
    )
    offset = client.get_offset()
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        wait = min(20, max(1, int(deadline - time.monotonic())))
        updates = client.call("getUpdates", {"offset": offset, "timeout": wait}, http_timeout=wait + 15)
        for upd in updates or []:
            offset = upd["update_id"] + 1
            client.save_offset(offset)
            msg = upd.get("message") or {}
            chat = msg.get("chat") or {}
            if chat.get("id"):
                cid = str(chat["id"])
                who = chat.get("username") or chat.get("first_name") or "usuario"
                client.send_message(
                    cid,
                    format_message(
                        "success",
                        "Chat ID detectado",
                        f"Tu chat_id es: {cid}\nAgrégalo a tu archivo .env.telegram (no versionado).",
                    ),
                )
                print(f"\n[OK] Mensaje recibido de {who}. Tu chat_id es: {cid}")
                print("\nGuarda esto en .env.telegram (excluido por .gitignore):")
                print(f"  {args.env_prefix}BOT_TOKEN=<tu_token>")
                print(f"  {args.env_prefix}CHAT_ID={cid}")
                return
    sys.exit("[TIMEOUT] No se recibió ningún mensaje en el tiempo configurado.")


def cmd_notify(args):
    token, chat_ids = parse_credentials(args, require_chat_id=True)
    runtime_dir = resolve_runtime_dir(token, args.runtime_dir)
    state_file = resolve_state_file(runtime_dir, args.state_file)
    project_dir = os.path.abspath(os.getcwd())
    project_name = Path(project_dir).name
    tagged_title = format_project_title(args.title, project_name, args.implementation)
    url = args.url or (detect_github_branch_url() if args.include_github_url else None)
    action = getattr(args, "action", "") or ""
    footer = args.footer
    if action in (REDEPLOY_ACTION, START_IMPL_ACTION) and not args.implementation:
        sys.exit(f"[ERROR] --action {action} requiere --implementation <nombre>.")
    if action == START_IMPL_ACTION and not is_daemon_running(runtime_dir):
        local_hint = (f"Sin escucha activa: inicia desde la compu con /apply-implementation {args.implementation} "
                      f"o desde Telegram con /run {project_name} {args.implementation} cuando la escucha esté activa.")
        footer = f"{footer}\n{local_hint}" if footer else local_hint
    if action == REDEPLOY_ACTION and not is_daemon_running(runtime_dir):
        # Sin daemon no hay quién escuche el botón: aviso plano con la variante local.
        local_hint = f"Sin escucha activa: corrige y relanza desde la compu con /apply-implementation {args.implementation} redeploy"
        footer = f"{footer}\n{local_hint}" if footer else local_hint
    text = format_message(args.level, tagged_title, args.body, footer=footer)
    markup = build_inline_keyboard("notify", [], url=url, url_label=args.url_label)
    if not args.dry_run:
        record_session_notice(runtime_dir, project_dir, args.implementation, args.level)

    if args.dry_run:
        print(json.dumps({
            "status": "dry_run",
            "chat_ids": chat_ids,
            "level": args.level,
            "action": action or None,
            "title": tagged_title,
            "runtime_dir": str(runtime_dir),
            "url": url,
            "html_preview": text,
        }, ensure_ascii=False, indent=2))
        return

    # Si es un aviso de presupuesto con daemon compartido activo, delegamos al daemon
    # para adjuntar botones [▶ Iniciar siguiente sesión] / [⏸ Pausar] con contexto del proyecto.
    if args.level == "budget" and args.implementation and is_daemon_running(runtime_dir):
        req_id = secrets.token_hex(4)
        req_path = runtime_dir / "requests" / f"{req_id}.json"
        req_path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(req_path, {
            "req_id": req_id,
            "kind": "budget",
            "level": "budget",
            "title": tagged_title,
            "question": args.body,
            "footer": args.footer or "El proceso sigue escuchando en segundo plano.",
            "url": url,
            "url_label": args.url_label,
            "project_key": make_project_key(project_dir, args.implementation),
            "project_dir": project_dir,
            "project_name": project_name,
            "output_path": args.output_path,
            "implementation": args.implementation,
            "created_at": now_iso(),
        })
        print(json.dumps({
            "status": "queued_to_daemon",
            "req_id": req_id,
            "project_name": project_name,
            "implementation": args.implementation,
            "sent_at": now_iso(),
        }, ensure_ascii=False))
        return

    # Despliegue fallido con daemon activo: el daemon adjunta [🛠 Corregir y relanzar] /
    # [⏸ Lo reviso en la compu] y escucha la pulsación (callback <req_id>:redeploy).
    if action == REDEPLOY_ACTION and is_daemon_running(runtime_dir):
        req_id = secrets.token_hex(4)
        _atomic_write_json(runtime_dir / "requests" / f"{req_id}.json", {
            "req_id": req_id,
            "kind": REDEPLOY_ACTION,
            "level": "error",
            "title": tagged_title,
            "question": args.body,
            "footer": args.footer,
            "url": url,
            "url_label": args.url_label,
            "project_key": make_project_key(project_dir, args.implementation),
            "project_dir": project_dir,
            "project_name": project_name,
            "output_path": args.output_path,
            "implementation": args.implementation,
            "created_at": now_iso(),
        })
        print(json.dumps({
            "status": "queued_to_daemon",
            "action": REDEPLOY_ACTION,
            "req_id": req_id,
            "project_name": project_name,
            "implementation": args.implementation,
            "sent_at": now_iso(),
        }, ensure_ascii=False))
        return

    # Plan listo (generate-implementation remoto) con daemon activo: el daemon adjunta
    # [▶ Iniciar implementación] / [⏸ Dejar planificada] (callback <req_id>:start).
    if action == START_IMPL_ACTION and is_daemon_running(runtime_dir):
        req_id = secrets.token_hex(4)
        _atomic_write_json(runtime_dir / "requests" / f"{req_id}.json", {
            "req_id": req_id,
            "kind": START_IMPL_ACTION,
            "level": args.level,
            "title": tagged_title,
            "question": args.body,
            "footer": args.footer,
            "url": url,
            "url_label": args.url_label,
            "project_key": make_project_key(project_dir, args.implementation),
            "project_dir": project_dir,
            "project_name": project_name,
            "output_path": args.output_path,
            "implementation": args.implementation,
            "created_at": now_iso(),
        })
        print(json.dumps({
            "status": "queued_to_daemon",
            "action": START_IMPL_ACTION,
            "req_id": req_id,
            "project_name": project_name,
            "implementation": args.implementation,
            "sent_at": now_iso(),
        }, ensure_ascii=False))
        return

    client = TelegramClient(token, state_file=state_file)
    sent = []
    for cid in chat_ids:
        res = client.send_message(cid, text, reply_markup=markup)
        sent.append({"chat_id": cid, "message_id": res.get("message_id")})
    print(json.dumps({"status": "sent", "messages": sent, "sent_at": now_iso()}, ensure_ascii=False))


def cmd_ask(args):
    token, chat_ids = parse_credentials(args, require_chat_id=True)
    runtime_dir = resolve_runtime_dir(token, args.runtime_dir)
    state_file = resolve_state_file(runtime_dir, args.state_file)
    project_dir = os.path.abspath(os.getcwd())
    project_name = Path(project_dir).name
    tagged_title = format_project_title(args.title, project_name, args.implementation)
    options = parse_option_specs(args.option)
    options_map = dict(options)
    req_id = secrets.token_hex(4)
    url = args.url or (detect_github_branch_url() if args.include_github_url else None)

    footer = args.footer or (
        "Pulsa un botón o haz Reply con texto libre a este mensaje."
        if options else
        "Haz Reply con texto libre a este mensaje (o /pause para detener)."
    )
    text = format_message(args.level, tagged_title, args.question, footer=footer)
    markup = build_inline_keyboard(req_id, options, url=url, url_label=args.url_label)
    if not getattr(args, "dry_run", False):
        record_session_notice(runtime_dir, project_dir, args.implementation, "ask")

    if args.dry_run:
        print(json.dumps({
            "status": "dry_run",
            "req_id": req_id,
            "chat_ids": chat_ids,
            "title": tagged_title,
            "runtime_dir": str(runtime_dir),
            "options": options,
            "url": url,
            "html_preview": text,
        }, ensure_ascii=False, indent=2))
        return

    # Si hay un daemon compartido escuchando para este bot, delegamos vía IPC (cero HTTP 409)
    if is_daemon_running(runtime_dir):
        req_dir = runtime_dir / "requests"
        rep_dir = runtime_dir / "replies"
        req_dir.mkdir(parents=True, exist_ok=True)
        rep_dir.mkdir(parents=True, exist_ok=True)
        req_file = req_dir / f"{req_id}.json"
        rep_file = rep_dir / f"{req_id}.json"
        _atomic_write_json(req_file, {
            "req_id": req_id,
            "kind": "ask",
            "level": args.level,
            "title": tagged_title,
            "question": args.question,
            "options": [{"key": k, "label": lbl} for k, lbl in options],
            "footer": footer,
            "url": url,
            "url_label": args.url_label,
            "project_key": make_project_key(project_dir, args.implementation or ""),
            "project_dir": project_dir,
            "project_name": project_name,
            "output_path": args.output_path,
            "implementation": args.implementation or "",
            "fix_hash": args.fix_hash or "",
            "created_at": now_iso(),
        })

        deadline = None if args.timeout <= 0 else (time.monotonic() + args.timeout)
        while True:
            if rep_file.exists():
                try:
                    result = json.loads(rep_file.read_text(encoding="utf-8"))
                    rep_file.unlink(missing_ok=True)
                except Exception:
                    result = {"status": "error"}
                print(json.dumps(result, ensure_ascii=False))
                return
            if deadline is not None and time.monotonic() >= deadline:
                marker = runtime_dir / "timed_out" / f"{req_id}.flag"
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text(now_iso(), encoding="utf-8")
                print(json.dumps({
                    "status": "timeout",
                    "req_id": req_id,
                    "daemon_listening": True,
                }, ensure_ascii=False))
                sys.exit(2)
            time.sleep(0.4)

    client = TelegramClient(token, state_file=state_file)
    client.flush_pending_updates()
    target_chat = chat_ids[0]
    sent_msg = client.send_message(target_chat, text, reply_markup=markup)
    msg_id = sent_msg.get("message_id")

    result = poll_for_response(
        client=client,
        allowed_chat_ids=chat_ids,
        target_chat_id=target_chat,
        req_id=req_id,
        options_map=options_map,
        timeout_sec=args.timeout,
    )

    if result["status"] == "answered":
        chosen = result.get("text") or result.get("label") or result.get("choice")
        updated = text + f"\n\n✅ <b>Decisión registrada:</b> {html.escape(str(chosen))}"
        client.edit_message_text(target_chat, msg_id, updated, reply_markup={"inline_keyboard": []})
        print(json.dumps(result, ensure_ascii=False))
        return

    updated = text + "\n\n⏱️ <i>Tiempo de espera agotado. La implementación quedó pausada.</i>"
    client.edit_message_text(target_chat, msg_id, updated, reply_markup={"inline_keyboard": []})
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(2)


# ── Helpers YAML sin dependencia obligatoria para `watch` ───────────────────

def load_yaml_file(path):
    """Carga YAML con PyYAML si está disponible; fallback ligero para claves estándar."""
    p = Path(path)
    if not p.exists():
        return {}
    raw = p.read_text(encoding="utf-8")
    if _pyyaml is not None:
        return _pyyaml.safe_load(raw) or {}
    return _fallback_parse_manifest(raw)


def _strip_yaml_scalar(val):
    val = val.strip()
    if "#" in val and not (val.startswith('"') or val.startswith("'")):
        val = val.split("#", 1)[0].strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        return val[1:-1]
    if val in ("null", "~", ""):
        return None
    if val == "true":
        return True
    if val == "false":
        return False
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    return val


def _fallback_parse_manifest(raw):
    """Parser mínimo (sin PyYAML) suficiente para leer estado, progreso y remote config."""
    data = {}
    lines = raw.splitlines()
    section = None
    subsection = None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0 and ":" in stripped and not stripped.startswith("-"):
            k, v = stripped.split(":", 1)
            k = k.strip()
            v = v.strip()
            if not v:
                section = k
                subsection = None
                data[k] = {}
            else:
                section = None
                subsection = None
                data[k] = _strip_yaml_scalar(v)
        elif indent == 2 and section and ":" in stripped and not stripped.startswith("-"):
            k, v = stripped.split(":", 1)
            k = k.strip()
            v = v.strip()
            if isinstance(data.get(section), dict):
                if not v:
                    subsection = k
                    data[section][k] = {}
                else:
                    subsection = None
                    data[section][k] = _strip_yaml_scalar(v)
        elif indent == 4 and section and subsection and ":" in stripped and not stripped.startswith("-"):
            k, v = stripped.split(":", 1)
            k = k.strip()
            v = v.strip()
            if isinstance(data.get(section), dict) and isinstance(data[section].get(subsection), dict):
                data[section][subsection][k] = _strip_yaml_scalar(v)
    return data


def save_decision_to_manifest(manifest_path, decision_entry, resolve_pending=True):
    """Registra la decisión en implementation.yaml preservando el resto del archivo."""
    p = Path(manifest_path)
    if not p.exists():
        return False
    if _pyyaml is not None:
        data = _pyyaml.safe_load(p.read_text(encoding="utf-8")) or {}
        decisions = data.get("decisions")
        if not isinstance(decisions, list):
            decisions = []
        decisions.append(decision_entry)
        data["decisions"] = decisions
        if resolve_pending and isinstance(data.get("pending_decision"), dict):
            data["pending_decision"]["status"] = "resolved"
            data["pending_decision"]["answer"] = decision_entry.get("decision")
            data["pending_decision"]["answered_at"] = decision_entry.get("at")
            data["pending_decision"]["answered_by"] = decision_entry.get("by")
        if data.get("status") in ("blocked", "waiting_decision"):
            data["status"] = "in_progress"
        log = data.get("log")
        if isinstance(log, list):
            log.append({
                "at": decision_entry.get("at", now_iso()),
                "event": "remote_decision_received",
                "detail": f"Decisión remota ({decision_entry.get('by')}): {decision_entry.get('decision')}",
            })
        p.write_text(_pyyaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return True

    # Fallback sin PyYAML: anexa bloque YAML limpio al final
    raw = p.read_text(encoding="utf-8")
    raw = re.sub(r'(?m)^status:\s*"?(?:blocked|waiting_decision)"?', 'status: "in_progress"', raw)
    raw = re.sub(r'(?m)^(\s*status:\s*)"?waiting"?', r'\1"resolved"', raw)
    safe_dec = str(decision_entry.get("decision", "")).replace('"', '\\"')
    safe_by = str(decision_entry.get("by", "telegram")).replace('"', '\\"')
    block = (
        f"\n# Decisión remota registrada el {decision_entry.get('at', now_iso())}\n"
        f"# ({safe_by}): {safe_dec}\n"
    )
    if "\ndecisions:" not in raw:
        block = (
            "\ndecisions:\n"
            f"  - at: \"{decision_entry.get('at', now_iso())}\"\n"
            f"    by: \"{safe_by}\"\n"
            f"    channel: \"telegram\"\n"
            f"    fix_hash: \"{decision_entry.get('fix_hash') or ''}\"\n"
            f"    decision: \"{safe_dec}\"\n"
        )
    p.write_text(raw + block, encoding="utf-8")
    return True


def summarize_manifest(manifest, impl_name):
    status = manifest.get("status", "unknown")
    progress = manifest.get("progress") or {}
    implemented = progress.get("implemented", "?")
    total = progress.get("total", "?")
    git_info = manifest.get("git") or {}
    branch = git_info.get("branch", "")
    title = manifest.get("title") or impl_name

    next_fix = None
    for fx in manifest.get("fixes") or []:
        if isinstance(fx, dict) and fx.get("status") == "pending":
            next_fix = fx
            break

    lines = [
        f"Implementación: {title} ({impl_name})",
        f"Estado: {status}",
        f"Avance: {implemented}/{total} fixes",
    ]
    if branch:
        lines.append(f"Rama: {branch}")
    if next_fix:
        wl = next_fix.get("workload") or {}
        size = wl.get("size", "?")
        pts = wl.get("points", "?")
        lines.append(f"Siguiente fix: {next_fix.get('hash', '?')} — {next_fix.get('title', '')} ({size}, {pts} pts)")
    return "\n".join(lines), branch


def load_remote_config(config_path):
    cfg = load_yaml_file(config_path)
    impl = cfg.get("implementations") or {}
    remote = impl.get("remote") or {}
    return remote


def cmd_watch(args):
    """Orquestador local que ejecuta sesiones CLI y coordina decisiones/presupuesto por Telegram."""
    remote_cfg = load_remote_config(args.config)
    if not args.env_file and remote_cfg.get("env_file"):
        cfg_env = Path(remote_cfg["env_file"])
        if cfg_env.exists():
            args.env_file = str(cfg_env)
    if args.env_prefix == "TELEGRAM_" and remote_cfg.get("env_prefix"):
        args.env_prefix = remote_cfg["env_prefix"]

    token, chat_ids = parse_credentials(args, require_chat_id=True)
    agent_cmd_tpl = args.agent_cmd or remote_cfg.get("agent_command") or 'claude -p "/apply-implementation {name}"'
    max_sessions = args.max_sessions if args.max_sessions is not None else int(remote_cfg.get("max_remote_sessions", 3))
    allow_remote_release = bool(remote_cfg.get("allow_remote_release", False))
    manifest_path = Path(args.output_path) / "implementations" / args.implementation_name / "implementation.yaml"

    if not manifest_path.exists():
        sys.exit(f"[ERROR] No se encontró el manifiesto: {manifest_path}")

    if args.dry_run:
        manifest = load_yaml_file(manifest_path)
        summary, branch = summarize_manifest(manifest, args.implementation_name)
        print(json.dumps({
            "status": "dry_run",
            "implementation": args.implementation_name,
            "manifest": str(manifest_path),
            "agent_command": agent_cmd_tpl.format(name=args.implementation_name, mode="continue"),
            "max_sessions": max_sessions,
            "allow_remote_release": allow_remote_release,
            "github_url": detect_github_branch_url(branch),
            "summary": summary,
        }, ensure_ascii=False, indent=2))
        return

    client = TelegramClient(token, state_file=args.state_file)
    target_chat = chat_ids[0]
    sessions_run = 0

    def status_callback():
        m = load_yaml_file(manifest_path)
        s, _ = summarize_manifest(m, args.implementation_name)
        return format_message("info", f"Estado de {args.implementation_name}", s)

    client.send_message(
        target_chat,
        format_message(
            "info",
            f"Orquestador iniciado: {args.implementation_name}",
            f"Máximo de sesiones remotas: {max_sessions}\nEnvía /status en cualquier momento para ver el avance.",
        ),
    )

    while True:
        sessions_run += 1
        mode = "continue"
        cmd_str = agent_cmd_tpl.format(name=args.implementation_name, mode=mode)
        print(f"[WATCH] Sesión {sessions_run}/{max_sessions}: ejecutando -> {cmd_str}")
        proc = subprocess.run(agent_argv(cmd_str), env={**agent_env(), "WORKFLOW_AGENTS_CHANNEL": "telegram"})
        print(f"[WATCH] Sesión finalizada con código {proc.returncode}")

        manifest = load_yaml_file(manifest_path)
        summary, branch = summarize_manifest(manifest, args.implementation_name)
        gh_url = detect_github_branch_url(branch)
        status = manifest.get("status", "unknown")
        pending_dec = manifest.get("pending_decision")

        # 1. ¿Terminó liberada o cancelada?
        if status in ("released", "canceled"):
            client.send_message(
                target_chat,
                format_message("success", f"Implementación {status}: {args.implementation_name}", summary),
                reply_markup=build_inline_keyboard("done", [], url=gh_url),
            )
            return

        # 2. ¿Hay una decisión pendiente que detuvo un fix?
        if isinstance(pending_dec, dict) and pending_dec.get("status") == "waiting":
            raw_opts = pending_dec.get("options") or []
            opt_specs = []
            for idx, item in enumerate(raw_opts, start=1):
                if isinstance(item, dict):
                    opt_specs.append(f"{item.get('key', f'opt{idx}')}:{item.get('label', str(item))}")
                else:
                    opt_specs.append(f"opt{idx}:{item}")
            opt_specs.append("pause:⏸ Pausar aquí")
            options = parse_option_specs(opt_specs)
            req_id = secrets.token_hex(4)
            q_body = (
                f"Fix: {pending_dec.get('fix_hash') or 'general'}\n\n"
                f"{pending_dec.get('question', 'Se requiere tu decisión para continuar.')}\n\n"
                f"{summary}"
            )
            msg_html = format_message(
                "decision",
                f"Decisión requerida — {args.implementation_name}",
                q_body,
                footer="Pulsa un botón o escribe tu decisión libremente.",
            )
            client.flush_pending_updates()
            sent = client.send_message(
                target_chat, msg_html, reply_markup=build_inline_keyboard(req_id, options, url=gh_url)
            )
            ans = poll_for_response(
                client, chat_ids, target_chat, req_id, dict(options),
                timeout_sec=args.decision_timeout, on_status_cmd=status_callback,
            )
            if ans["status"] != "answered" or ans.get("choice") == "pause":
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + "\n\n⏸️ <i>Implementación pausada.</i>",
                    reply_markup={"inline_keyboard": []},
                )
                return

            decision_text = ans.get("text") or ans.get("label") or ans.get("choice")
            save_decision_to_manifest(manifest_path, {
                "at": ans["answered_at"],
                "by": ans["answered_by"],
                "channel": "telegram",
                "fix_hash": pending_dec.get("fix_hash"),
                "question": pending_dec.get("question"),
                "decision": decision_text,
            })
            client.edit_message_text(
                target_chat, sent.get("message_id"),
                msg_html + f"\n\n✅ <b>Decisión:</b> {html.escape(str(decision_text))}\n🔄 Reanudando…",
                reply_markup={"inline_keyboard": []},
            )
            continue

        # 3a. ¿Release integrado pero con despliegue fallido? → ofrecer corregir y relanzar.
        if deploy_failed_in_manifest(manifest):
            local_cmd = f"/apply-implementation {args.implementation_name} redeploy"
            attempts = redeploy_attempts_from_manifest(manifest)
            max_att = _int_or(remote_cfg.get("max_redeploy_attempts"), DEFAULT_MAX_REDEPLOY_ATTEMPTS)
            options = redeploy_options(attempts, max_att) if allow_remote_release else []
            if not options:
                reason = (
                    f"Se alcanzó el tope de {max_att} intentos remotos de corrección."
                    if allow_remote_release else
                    "El release remoto está desactivado (allow_remote_release: false)."
                )
                client.send_message(
                    target_chat,
                    format_message(
                        "error",
                        f"Despliegue fallido: {args.implementation_name}",
                        summary + f"\n\nEl código ya está integrado; falló el despliegue. {reason}\n"
                        f"Corrige y relanza desde la compu con:\n{local_cmd}",
                    ),
                    reply_markup=build_inline_keyboard("rdp", [], url=gh_url),
                )
                return
            req_id = secrets.token_hex(4)
            msg_html = format_message(
                "error",
                f"Despliegue fallido: {args.implementation_name}",
                summary + "\n\nEl código ya está integrado; falló el despliegue.",
                footer=(
                    f"🛠 Corregir y relanzar: diagnostica, corrige en hotfix/{args.implementation_name}-deploy, "
                    f"valida y pide confirmación antes de subir (intento {attempts + 1}/{max_att})."
                ),
            )
            client.flush_pending_updates()
            sent = client.send_message(
                target_chat, msg_html, reply_markup=build_inline_keyboard(req_id, options, url=gh_url)
            )
            ans = poll_for_response(
                client, chat_ids, target_chat, req_id, dict(options),
                timeout_sec=args.decision_timeout, on_status_cmd=status_callback,
            )
            if ans["status"] == "answered" and ans.get("choice") == REDEPLOY_ACTION:
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + "\n\n🛠 <b>Lanzando agente de corrección…</b>",
                    reply_markup={"inline_keyboard": []},
                )
                rdp_cmd = agent_cmd_tpl.format(
                    name=agent_target_name(args.implementation_name, REDEPLOY_ACTION), mode=REDEPLOY_ACTION
                )
                subprocess.run(agent_argv(rdp_cmd), env={**agent_env(), "WORKFLOW_AGENTS_CHANNEL": "telegram"})
                final_m = load_yaml_file(manifest_path)
                final_s, _ = summarize_manifest(final_m, args.implementation_name)
                client.send_message(
                    target_chat,
                    format_message(
                        "success" if final_m.get("status") == "released" else "error",
                        f"Resultado de corrección y relanzamiento: {args.implementation_name}",
                        final_s,
                    ),
                )
            else:
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + f"\n\n⏸️ <i>Queda para revisarlo en la compu: {html.escape(local_cmd)}</i>",
                    reply_markup={"inline_keyboard": []},
                )
            return

        # 3. ¿Lista para release?
        if status == "ready_to_release":
            if not allow_remote_release:
                client.send_message(
                    target_chat,
                    format_message(
                        "release",
                        f"Lista para release: {args.implementation_name}",
                        summary + "\n\nTodos los fixes terminaron. "
                        "El release remoto está desactivado por seguridad: libera desde tu compu con:\n"
                        f"/apply-implementation {args.implementation_name} release",
                    ),
                    reply_markup=build_inline_keyboard("rel", [], url=gh_url),
                )
                return

            confirm_phrase = f"LIBERAR {args.implementation_name}"
            req_id = secrets.token_hex(4)
            options = parse_option_specs(["pause:⏸ Esperar a volver a la compu"])
            msg_html = format_message(
                "release",
                f"Confirmar release a producción: {args.implementation_name}",
                summary + f"\n\nPara liberar a producción responde exactamente:\n{confirm_phrase}",
            )
            client.flush_pending_updates()
            sent = client.send_message(
                target_chat, msg_html, reply_markup=build_inline_keyboard(req_id, options, url=gh_url)
            )
            ans = poll_for_response(
                client, chat_ids, target_chat, req_id, dict(options),
                timeout_sec=args.decision_timeout, on_status_cmd=status_callback,
                expect_exact_text=confirm_phrase,
            )
            if ans["status"] == "answered" and ans.get("text") == confirm_phrase:
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + "\n\n🚀 <b>Confirmado. Ejecutando release…</b>",
                    reply_markup={"inline_keyboard": []},
                )
                rel_cmd = agent_cmd_tpl.format(name=f"{args.implementation_name} release", mode="release")
                subprocess.run(agent_argv(rel_cmd), env={**agent_env(), "WORKFLOW_AGENTS_CHANNEL": "telegram"})
                final_m = load_yaml_file(manifest_path)
                final_s, _ = summarize_manifest(final_m, args.implementation_name)
                client.send_message(
                    target_chat,
                    format_message("success", f"Resultado de release: {args.implementation_name}", final_s),
                )
            else:
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + "\n\n⏸️ <i>Release pospuesto hasta volver a la compu.</i>",
                    reply_markup={"inline_keyboard": []},
                )
            return

        # 4. ¿Bloqueada sin pregunta estructurada?
        if status == "blocked" or proc.returncode != 0:
            req_id = secrets.token_hex(4)
            options = parse_option_specs(["retry:🔄 Reintentar sesión", "pause:⏸ Pausar aquí"])
            msg_html = format_message(
                "error",
                f"Implementación bloqueada: {args.implementation_name}",
                summary + f"\nCódigo de salida del agente: {proc.returncode}",
                footer="Revisa la rama en GitHub o decide si reintentar/pausar.",
            )
            client.flush_pending_updates()
            sent = client.send_message(
                target_chat, msg_html, reply_markup=build_inline_keyboard(req_id, options, url=gh_url)
            )
            ans = poll_for_response(
                client, chat_ids, target_chat, req_id, dict(options),
                timeout_sec=args.decision_timeout, on_status_cmd=status_callback,
            )
            if ans["status"] == "answered" and ans.get("choice") == "retry":
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + "\n\n🔄 <b>Reintentando…</b>",
                    reply_markup={"inline_keyboard": []},
                )
                continue
            client.edit_message_text(
                target_chat, sent.get("message_id"),
                msg_html + "\n\n⏸️ <i>Pausada.</i>",
                reply_markup={"inline_keyboard": []},
            )
            return

        # 5. Presupuesto / tope de sesión alcanzado y aún quedan fixes pendientes
        progress = manifest.get("progress") or {}
        if progress.get("implemented") == progress.get("total") and progress.get("total"):
            client.send_message(
                target_chat,
                format_message("success", f"Fixes completados: {args.implementation_name}", summary),
                reply_markup=build_inline_keyboard("fin", [], url=gh_url),
            )
            return

        if sessions_run >= max_sessions:
            req_id = secrets.token_hex(4)
            options = parse_option_specs(["extra:➕ Permitir 1 sesión más", "pause:⏸ Detener aquí"])
            msg_html = format_message(
                "budget",
                f"Presupuesto y tope remoto alcanzados ({sessions_run}/{max_sessions})",
                summary + "\n\nSe alcanzó el tope de sesiones remotas configuradas.",
            )
            client.flush_pending_updates()
            sent = client.send_message(
                target_chat, msg_html, reply_markup=build_inline_keyboard(req_id, options, url=gh_url)
            )
            ans = poll_for_response(
                client, chat_ids, target_chat, req_id, dict(options),
                timeout_sec=args.decision_timeout, on_status_cmd=status_callback,
            )
            if ans["status"] == "answered" and ans.get("choice") == "extra":
                max_sessions += 1
                client.edit_message_text(
                    target_chat, sent.get("message_id"),
                    msg_html + "\n\n▶️ <b>Iniciando 1 sesión adicional…</b>",
                    reply_markup={"inline_keyboard": []},
                )
                continue
            client.edit_message_text(
                target_chat, sent.get("message_id"),
                msg_html + "\n\n⏸️ <i>Orquestador detenido.</i>",
                reply_markup={"inline_keyboard": []},
            )
            return

        req_id = secrets.token_hex(4)
        options = parse_option_specs([
            "continue:▶ Iniciar siguiente sesión",
            "pause:⏸ Pausar aquí",
        ])
        msg_html = format_message(
            "budget",
            f"Presupuesto de sesión agotado — {args.implementation_name}",
            summary + f"\nSesión remota {sessions_run}/{max_sessions} completada.",
            footer="¿Quieres iniciar una nueva sesión con contexto limpio?",
        )
        client.flush_pending_updates()
        sent = client.send_message(
            target_chat, msg_html, reply_markup=build_inline_keyboard(req_id, options, url=gh_url)
        )
        ans = poll_for_response(
            client, chat_ids, target_chat, req_id, dict(options),
            timeout_sec=args.decision_timeout, on_status_cmd=status_callback,
        )
        if ans["status"] == "answered" and ans.get("choice") == "continue":
            client.edit_message_text(
                target_chat, sent.get("message_id"),
                msg_html + "\n\n▶️ <b>Iniciando siguiente sesión…</b>",
                reply_markup={"inline_keyboard": []},
            )
            continue
        client.edit_message_text(
            target_chat, sent.get("message_id"),
            msg_html + "\n\n⏸️ <i>Pausada por el desarrollador.</i>",
            reply_markup={"inline_keyboard": []},
        )
        return


# ── Daemon compartido por Bot Token (soporta múltiples proyectos en paralelo) ──

def token_fingerprint(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()[:12]


def resolve_runtime_dir(token, explicit_dir=""):
    if explicit_dir:
        d = Path(explicit_dir).expanduser().resolve()
    else:
        d = Path.home() / ".workflow-agents" / "telegram-daemons" / token_fingerprint(token)
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def resolve_state_file(runtime_dir, explicit_state_file=""):
    if explicit_state_file:
        return Path(explicit_state_file)
    return Path(runtime_dir) / "offset"


def make_project_key(project_dir, impl_name):
    return f"{os.path.abspath(project_dir)}::{impl_name or ''}"


def notice_path(runtime_dir, project_key):
    return Path(runtime_dir) / "notices" / f"{_digest(project_key)}.json"


def record_session_notice(runtime_dir, project_dir, impl_name, level=""):
    """Marca que la sesión de este proyecto·implementación avisó o preguntó por Telegram
    (el vigilante del daemon distingue un cierre normal de una sesión que murió callada)."""
    if not impl_name:
        return
    try:
        key = make_project_key(project_dir, impl_name)
        _atomic_write_json(notice_path(runtime_dir, key), {"project_key": key, "level": level, "ts": time.time()})
    except Exception:
        pass


def last_session_notice_ts(runtime_dir, project_key):
    try:
        return float(json.loads(notice_path(runtime_dir, project_key).read_text(encoding="utf-8")).get("ts") or 0)
    except Exception:
        return 0.0


def format_project_title(title, project_name, impl_name=""):
    tag = f"[{project_name} · {impl_name}]" if impl_name else f"[{project_name}]"
    if project_name and f"[{project_name}" in title:
        return title
    return f"{tag} {title}"


def _atomic_write_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + f".{os.getpid()}.{secrets.token_hex(3)}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


class _FileLock:
    """Lock exclusivo por archivo (POSIX fcntl.flock; no-op best-effort en otros OS)."""

    def __init__(self, lock_path):
        self.lock_path = Path(lock_path)
        self.fh = None

    def __enter__(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.lock_path, "a+", encoding="utf-8")
        if _fcntl is not None:
            _fcntl.flock(self.fh.fileno(), _fcntl.LOCK_EX)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.fh is not None:
            if _fcntl is not None:
                try:
                    _fcntl.flock(self.fh.fileno(), _fcntl.LOCK_UN)
                except OSError:
                    pass
            try:
                self.fh.close()
            except OSError:
                pass


def _pid_alive(pid):
    if not pid or int(pid) <= 0:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def read_daemon_info(runtime_dir):
    pid_file = Path(runtime_dir) / "daemon.pid"
    if not pid_file.exists():
        return None
    try:
        info = json.loads(pid_file.read_text(encoding="utf-8"))
        if _pid_alive(info.get("pid")):
            return info
    except Exception:
        pass
    try:
        pid_file.unlink(missing_ok=True)
    except OSError:
        pass
    return None


def is_daemon_running(runtime_dir):
    return read_daemon_info(runtime_dir) is not None


def load_projects_registry(runtime_dir):
    p = Path(runtime_dir) / "projects.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_projects_registry(runtime_dir, projects_dict):
    _atomic_write_json(Path(runtime_dir) / "projects.json", projects_dict)


def register_project_in_daemon(runtime_dir, project_dir, impl_name, remote_cfg, config_path, output_path):
    key = make_project_key(project_dir, impl_name)
    projects = load_projects_registry(runtime_dir)
    prev = projects.get(key) or {}
    now = now_iso()
    projects[key] = {
        "key": key,
        "project_name": Path(project_dir).name,
        "project_dir": os.path.abspath(project_dir),
        "implementation": impl_name,
        "config": config_path,
        "output_path": output_path,
        "agent_command": remote_cfg.get("agent_command") or prev.get("agent_command") or "",
        "max_remote_sessions": int(remote_cfg.get("max_remote_sessions", prev.get("max_remote_sessions", 3))),
        "allow_remote_release": bool(remote_cfg.get("allow_remote_release", prev.get("allow_remote_release", False))),
        "max_redeploy_attempts": _int_or(remote_cfg.get("max_redeploy_attempts", prev.get("max_redeploy_attempts")), DEFAULT_MAX_REDEPLOY_ATTEMPTS),
        "sessions_started": int(prev.get("sessions_started", 0)),
        "redeploy_launches": int(prev.get("redeploy_launches", 0)),
        "paused": False,
        "registered_at": prev.get("registered_at") or now,
        "updated_at": now,
    }
    save_projects_registry(runtime_dir, projects)
    return key, projects


# ── Corrección y relanzamiento de un despliegue fallido (mode: redeploy) ────

REDEPLOY_ACTION = "redeploy"
DEFAULT_MAX_REDEPLOY_ATTEMPTS = 2
REDEPLOY_MARKER_MAX_AGE_SEC = 6 * 3600
REDEPLOY_REQUEST_MAX_AGE_SEC = 7 * 86400
REDEPLOY_OPTIONS = [
    ("redeploy", "🛠 Corregir y relanzar"),
    ("later", "⏸ Lo reviso en la compu"),
]


def _int_or(val, default):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def deploy_failed_in_manifest(manifest):
    """True si la implementación ya está integrada pero su despliegue falló:
    `status: ready_to_release` y la última ejecución con resultado en
    `release.executed` terminó en failed/error."""
    if not isinstance(manifest, dict) or manifest.get("status") != "ready_to_release":
        return False
    release = manifest.get("release") or {}
    executed = release.get("executed") if isinstance(release, dict) else None
    if not isinstance(executed, list):
        return False
    for item in reversed(executed):
        if isinstance(item, dict) and item.get("result"):
            return str(item.get("result")).lower() in ("failed", "error", "failure")
    return False


def redeploy_attempts_from_manifest(manifest):
    release = (manifest or {}).get("release") if isinstance(manifest, dict) else None
    if not isinstance(release, dict):
        return 0
    return _int_or(release.get("redeploy_attempts"), 0)


def redeploy_attempts(entry, manifest):
    """Intentos ya usados: el mayor entre el manifiesto (lo registra el agente) y
    los lanzamientos remotos del daemon (cubre sesiones que murieron antes de escribir)."""
    return max(redeploy_attempts_from_manifest(manifest), _int_or((entry or {}).get("redeploy_launches"), 0))


def redeploy_options(attempts, max_attempts):
    """Botones del aviso de despliegue fallido; vacío si se alcanzó el tope."""
    return list(REDEPLOY_OPTIONS) if attempts < max_attempts else []


def redeploy_marker_path(runtime_dir, project_key):
    digest = hashlib.sha256(str(project_key).encode("utf-8")).hexdigest()[:16]
    return Path(runtime_dir) / "redeploy-running" / f"{digest}.json"


def redeploy_in_progress(runtime_dir, project_key, now_ts=None):
    """Devuelve el marcador si hay una corrección en curso para ese proyecto/implementación.
    Limpia marcadores de procesos terminados o más viejos que REDEPLOY_MARKER_MAX_AGE_SEC."""
    path = redeploy_marker_path(runtime_dir, project_key)
    if not path.exists():
        return None
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        info = {}
    pid = _int_or(info.get("pid"), 0)
    started = float(info.get("started_ts") or 0)
    now_ts = time.time() if now_ts is None else now_ts
    alive = False
    if pid > 0:
        try:
            # Recoge al hijo si ya terminó (evita zombis que _pid_alive vería vivos).
            done_pid, _ = os.waitpid(pid, os.WNOHANG)
            alive = done_pid == 0
        except ChildProcessError:
            alive = _pid_alive(pid)
        except OSError:
            alive = False
    if alive and (now_ts - started) < REDEPLOY_MARKER_MAX_AGE_SEC:
        return info
    path.unlink(missing_ok=True)
    return None


def write_redeploy_marker(runtime_dir, project_key, pid, attempt):
    _atomic_write_json(redeploy_marker_path(runtime_dir, project_key), {
        "project_key": project_key,
        "pid": int(pid or 0),
        "attempt": int(attempt),
        "started_at": now_iso(),
        "started_ts": time.time(),
    })


def agent_target_name(impl_name, mode):
    """Argumento {name} del agent_command: '<impl>' o '<impl> <modo>' para release/redeploy."""
    return f"{impl_name} {mode}" if mode in ("release", REDEPLOY_ACTION) else impl_name


# ── Creación y lanzamiento remotos de implementaciones + canal de control (1.7.0) ──
#
# - Descubrimiento: el daemon conoce proyectos aunque no tengan implementación activa a
#   partir de `known_projects.json` (runtime dir; se alimenta en `daemon start`, `configure`
#   y `session start`) y de `~/.workflow-agents/installations.json`. Solo se aceptan los que
#   tienen `implementations.remote.enabled: true` y el mismo bot (huella del token).
#   Desde Telegram solo llega un NOMBRE de proyecto; nunca una ruta.
# - Canal de control (`control: remote | local` en implementation.yaml): las sesiones
#   lanzadas por el daemon reciben WORKFLOW_AGENTS_CHANNEL=telegram; sin ella son locales.
# - Marcadores de sesión (`sessions/` en el runtime dir): uno por proyecto·implementación,
#   con pid (lanzadas por el daemon) o heartbeat (sesiones locales). Un solo agente por
#   árbol de trabajo: /new y /run se rechazan si hay otra sesión viva en ese proyecto.

CHANNEL_ENV = "WORKFLOW_AGENTS_CHANNEL"
REQUEST_FILE_ENV = "WORKFLOW_AGENTS_REQUEST_FILE"
IMPL_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
MAX_REMOTE_DESCRIPTION = 2000
START_IMPL_ACTION = "start_impl"
START_IMPL_OPTIONS = [
    ("start", "▶ Iniciar implementación"),
    ("later", "⏸ Dejar planificada"),
]
SUGGEST_KIND = "suggest"
RUNNABLE_STATUSES = ("planned", "in_progress", "blocked")
ACTIVE_STATUSES = ("planned", "in_progress", "blocked", "ready_to_release")
SESSION_MARKER_MAX_AGE_SEC = 12 * 3600
LOCAL_SESSION_TTL_SEC = 3 * 3600
CREATE_REQUEST_MAX_AGE_SEC = 7 * 86400
DISCOVERY_CACHE_SEC = 60
PERSISTED_REQUEST_KINDS = (REDEPLOY_ACTION, START_IMPL_ACTION)

# ── Vigilancia de sesiones y del propio daemon (1.7.1) ──
# - Una sesión lanzada por el daemon que termina sin haber avisado (budget, decisión, bloqueo,
#   release) o dejando el árbol sucio se reporta a Telegram con botones para guardar lo que
#   quedó a medias en un stash y relanzar, o revisarlo en la compu.
# - Una sesión viva sin commits ni cambios del manifiesto durante STALL_ALERT_SEC se avisa una vez.
# - Un solo daemon por bot: nunca se borra un daemon.pid ajeno, el daemon que no es dueño del
#   daemon.pid se retira, y ante HTTP 409 persistente se eliminan duplicados locales del mismo
#   runtime dir o, si no hay, se avisa que otro equipo usa el bot.
INTERRUPTED_KIND = "interrupted"
INTERRUPTED_OPTIONS_DIRTY = [
    ("recover", "♻ Guardar lo hecho en stash y relanzar"),
    ("pause", "⏸ Lo reviso en la compu"),
]
INTERRUPTED_OPTIONS_CLEAN = [
    ("recover", "▶ Relanzar sesión"),
    ("pause", "⏸ Lo reviso en la compu"),
]
ENDED_SESSIONS_DIR = "sessions-ended"
WATCHDOG_EVERY_SEC = 30
STALL_ALERT_SEC = 90 * 60
CONFLICT_ACT_AFTER_SEC = 90
CONFLICT_ALERT_EVERY_SEC = 3600
QUIET_END_STATUSES = ("released", "canceled")

BOT_COMMANDS = [
    ("help", "Comandos y sugerencias de próximas ejecuciones"),
    ("projects", "Proyectos conocidos y sus implementaciones"),
    ("status", "Estado de las implementaciones activas"),
    ("new", "<proyecto> <nombre> <descripción> · planifica una implementación"),
    ("run", "<proyecto> <nombre> · inicia o continúa una implementación"),
    ("take", "<proyecto> <nombre> · pasa el control a Telegram"),
    ("pause", "[proyecto] · pausa relanzamientos"),
    ("resume", "[proyecto] · retira la pausa"),
    ("stop", "Detiene el proceso de escucha"),
]


def read_env_values(path):
    """Lee KEY=VALUE de un .env sin tocar os.environ (para comparar el token de otros proyectos)."""
    values = {}
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except OSError:
        return values
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        values[k.strip()] = v
    return values


def _digest(text, n=16):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:n]


def load_known_projects(runtime_dir):
    p = Path(runtime_dir) / "known_projects.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def register_known_project(runtime_dir, project_dir, config_path="fixes-config.yaml", output_path=".ia/results", token=None):
    """Registra el proyecto en known_projects.json (para /projects, /new y /run aunque no tenga implementación activa)."""
    project_dir = os.path.abspath(project_dir)
    cfg = str(config_path or "fixes-config.yaml")
    if os.path.isabs(cfg):
        try:
            cfg = os.path.relpath(cfg, project_dir)
        except ValueError:
            pass
    with _FileLock(Path(runtime_dir) / "daemon.lock"):
        known = load_known_projects(runtime_dir)
        prev = known.get(project_dir) or {}
        known[project_dir] = {
            "project_dir": project_dir,
            "project_name": Path(project_dir).name,
            "config": cfg,
            "output_path": output_path or prev.get("output_path") or ".ia/results",
            "token_hash": token_fingerprint(token) if token else prev.get("token_hash"),
            "registered_at": prev.get("registered_at") or now_iso(),
            "updated_at": now_iso(),
        }
        _atomic_write_json(Path(runtime_dir) / "known_projects.json", known)
    return known[project_dir]


def load_project_config(project_dir, config_rel="fixes-config.yaml"):
    """Devuelve (implementations, remote) leídos en caliente de fixes-config.yaml del proyecto."""
    cfg_path = Path(project_dir) / (config_rel or "fixes-config.yaml")
    if not cfg_path.exists():
        return {}, {}
    try:
        cfg = load_yaml_file(cfg_path) or {}
    except Exception:
        return {}, {}
    impl = cfg.get("implementations") if isinstance(cfg, dict) else None
    impl = impl if isinstance(impl, dict) else {}
    remote = impl.get("remote") if isinstance(impl.get("remote"), dict) else {}
    return impl, remote


def discover_projects(runtime_dir, token):
    """Proyectos de esta máquina habilitados para este bot.

    Fuentes: known_projects.json (runtime dir) + ~/.workflow-agents/installations.json.
    Filtro: remote.enabled true y misma huella de token (leída de su env_file, o la registrada
    por `daemon start`/`configure` en known_projects.json)."""
    own = token_fingerprint(token)
    candidates = {}
    for d, ent in load_known_projects(runtime_dir).items():
        candidates[os.path.abspath(d)] = {"config": ent.get("config") or "fixes-config.yaml",
                                          "output_path": ent.get("output_path") or ".ia/results",
                                          "token_hash": ent.get("token_hash"), "source": "known"}
    try:
        reg = json.loads((Path.home() / ".workflow-agents" / "installations.json").read_text(encoding="utf-8"))
        for item in reg.get("installations") or []:
            d = item.get("project_path") if isinstance(item, dict) else None
            if d and os.path.isabs(d) and os.path.abspath(d) not in candidates:
                candidates[os.path.abspath(d)] = {"config": "fixes-config.yaml", "output_path": ".ia/results",
                                                  "token_hash": None, "source": "installations"}
    except Exception:
        pass
    found = []
    for d, c in candidates.items():
        if not os.path.isdir(d):
            continue
        impl_cfg, remote = load_project_config(d, c["config"])
        if not remote or remote.get("enabled") is not True:
            continue
        prefix = remote.get("env_prefix") or "TELEGRAM_"
        env_file = remote.get("env_file") or ".env.telegram"
        env_path = Path(env_file) if os.path.isabs(env_file) else Path(d) / env_file
        tok = read_env_values(env_path).get(f"{prefix}BOT_TOKEN", "").strip()
        same_bot = (tok and token_fingerprint(tok) == own) or (not tok and c.get("token_hash") == own)
        if not same_bot:
            continue
        found.append({
            "name": Path(d).name,
            "project_dir": d,
            "config": c["config"],
            "output_path": c["output_path"],
            "impl_cfg": impl_cfg,
            "remote": remote,
        })
    found.sort(key=lambda x: x["name"].lower())
    return found


def resolve_project_by_name(projects, name):
    """Resuelve un nombre de proyecto (sin rutas) a uno conocido. Devuelve (info, error)."""
    name = (name or "").strip()
    if not name or not PROJECT_NAME_RE.match(name):
        return None, "Nombre de proyecto inválido."
    matches = [p for p in projects if p["name"].lower() == name.lower()]
    if len(matches) == 1:
        return matches[0], None
    known = ", ".join(p["name"] for p in projects) or "ninguno"
    if not matches:
        return None, f"Proyecto desconocido: {name}. Conocidos: {known}."
    return None, f"El nombre {name} es ambiguo (varios proyectos con ese nombre); renombra la carpeta de uno de ellos."


def manifest_path_for(project_dir, output_path, impl_name):
    return Path(project_dir) / (output_path or ".ia/results") / "implementations" / impl_name / "implementation.yaml"


def effective_control(manifest, in_registry):
    """Canal de control: el campo `control` del manifiesto manda; sin él, `remote` si la
    implementación tiene entrada en projects.json del daemon; si no, `local`."""
    ctl = (manifest or {}).get("control") if isinstance(manifest, dict) else None
    if ctl in ("remote", "local"):
        return ctl
    return "remote" if in_registry else "local"


def set_manifest_control(manifest_path, control, by, reason=""):
    """Fija `control`, `control_since`, `control_by` y deja constancia en `decisions` y `log`."""
    p = Path(manifest_path)
    if not p.exists():
        return False
    at = now_iso()
    if _pyyaml is not None:
        data = _pyyaml.safe_load(p.read_text(encoding="utf-8")) or {}
        prev = data.get("control")
        data["control"] = control
        data["control_since"] = at
        data["control_by"] = by
        decisions = data.get("decisions") if isinstance(data.get("decisions"), list) else []
        decisions.append({"at": at, "by": by, "channel": "telegram" if control == "remote" else "local",
                          "question": "Canal de control", "decision": f"control: {prev or 'sin definir'} → {control}"})
        data["decisions"] = decisions
        log = data.get("log")
        if isinstance(log, list):
            log.append({"at": at, "event": "control_changed", "detail": f"{prev or 'sin definir'} → {control} ({by}){': ' + reason if reason else ''}"})
        p.write_text(_pyyaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return True
    raw = p.read_text(encoding="utf-8")
    fields = {"control": control, "control_since": at, "control_by": by}
    for k, v in fields.items():
        line = f'{k}: "{v}"'
        if re.search(rf"(?m)^{k}:", raw):
            raw = re.sub(rf"(?m)^{k}:.*$", line, raw)
        elif re.search(r"(?m)^status:", raw):
            raw = re.sub(r"(?m)^(status:.*)$", lambda m: m.group(1) + "\n" + line, raw, count=1)
        else:
            raw = raw.rstrip("\n") + "\n" + line + "\n"
    raw = raw.rstrip("\n") + f"\n# control_changed {at}: → {control} ({by})\n"
    p.write_text(raw, encoding="utf-8")
    return True


def session_marker_path(runtime_dir, project_key):
    return Path(runtime_dir) / "sessions" / f"{_digest(project_key)}.json"


def write_session_marker(runtime_dir, project_key, project_dir, impl_name, pid=0, channel="telegram", mode="continue"):
    now = time.time()
    _atomic_write_json(session_marker_path(runtime_dir, project_key), {
        "project_key": project_key,
        "project_dir": os.path.abspath(project_dir),
        "implementation": impl_name,
        "pid": int(pid or 0),
        "channel": channel,
        "mode": mode,
        "started_at": now_iso(),
        "started_ts": now,
        "heartbeat_ts": now,
    })


def _marker_alive(info, now_ts=None, max_age=SESSION_MARKER_MAX_AGE_SEC):
    now_ts = time.time() if now_ts is None else now_ts
    pid = _int_or(info.get("pid"), 0)
    if pid > 0:
        try:
            done_pid, _ = os.waitpid(pid, os.WNOHANG)
            alive = done_pid == 0
        except ChildProcessError:
            alive = _pid_alive(pid)
        except OSError:
            alive = False
        return alive and (now_ts - float(info.get("started_ts") or 0)) < max_age
    # Sesión local: vive mientras su heartbeat (session start) sea reciente.
    return (now_ts - float(info.get("heartbeat_ts") or info.get("started_ts") or 0)) < LOCAL_SESSION_TTL_SEC


def active_sessions(runtime_dir, project_dir=None, project_key=None):
    """Sesiones vivas (marcadores de sesión y de redeploy); limpia los marcadores muertos."""
    out = []
    target_dir = os.path.abspath(project_dir) if project_dir else None
    for sub in ("sessions", "redeploy-running"):
        d = Path(runtime_dir) / sub
        if not d.exists():
            continue
        for f in d.glob("*.json"):
            try:
                info = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                f.unlink(missing_ok=True)
                continue
            key = info.get("project_key") or ""
            pdir = info.get("project_dir") or key.split("::", 1)[0]
            if sub == "redeploy-running":
                info.setdefault("mode", REDEPLOY_ACTION)
                info.setdefault("channel", "telegram")
                info.setdefault("implementation", key.split("::", 1)[1] if "::" in key else "")
            if not _marker_alive(info, max_age=(REDEPLOY_MARKER_MAX_AGE_SEC if sub == "redeploy-running" else SESSION_MARKER_MAX_AGE_SEC)):
                if sub == "sessions" and _int_or(info.get("pid"), 0) > 0 and info.get("channel") == "telegram":
                    # Sesión del daemon que terminó: la revisa el vigilante (¿avisó? ¿árbol sucio?).
                    ended_dir = Path(runtime_dir) / ENDED_SESSIONS_DIR
                    ended_dir.mkdir(parents=True, exist_ok=True)
                    info["ended_ts"] = time.time()
                    try:
                        _atomic_write_json(ended_dir / f.name, info)
                    except Exception:
                        pass
                f.unlink(missing_ok=True)
                continue
            if target_dir and os.path.abspath(pdir) != target_dir:
                continue
            if project_key and key != project_key:
                continue
            out.append(info)
    return out


def _git(project_dir, *args, timeout=15):
    try:
        res = subprocess.run(["git", "-C", str(project_dir), *args], capture_output=True, text=True,
                             timeout=timeout, env=agent_env(), stdin=subprocess.DEVNULL)
    except Exception:
        return None
    return res if res.returncode == 0 else None


def git_untracked_paths(project_dir):
    res = _git(project_dir, "ls-files", "--others", "--exclude-standard")
    if res is None:
        return []
    return [x for x in res.stdout.splitlines() if x.strip()]


def git_last_commit(project_dir):
    """(timestamp, '<hash> <asunto>') del último commit de HEAD; (0, '') si falla."""
    res = _git(project_dir, "log", "-1", "--format=%ct%x09%h %s")
    if res is None or not res.stdout.strip():
        return 0, ""
    ts, _, desc = res.stdout.strip().partition("\t")
    return _int_or(ts, 0), desc


def stash_interrupted_work(project_dir, impl_name):
    """Guarda en un stash (incluye no versionados no ignorados) lo que dejó una sesión
    interrumpida. Es reversible (`git stash list` / `git stash pop`). Devuelve (ok, detalle)."""
    msg = f"workflow-agents: sesión interrumpida de {impl_name} ({now_iso()})"
    res = _git(project_dir, "stash", "push", "-u", "-m", msg, timeout=60)
    if res is None:
        return False, "git stash falló"
    return True, msg


def local_daemon_pids(runtime_dir):
    """PIDs de procesos `_daemon-run` (no el envoltorio caffeinate) de este runtime dir."""
    try:
        res = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=10)
    except Exception:
        return []
    needle = f"--runtime-dir {runtime_dir}"
    out = []
    for line in res.stdout.splitlines():
        pid_s, _, cmd = line.strip().partition(" ")
        if "_daemon-run" in cmd and needle in cmd and not cmd.lstrip().startswith("caffeinate"):
            pid = _int_or(pid_s, 0)
            if pid > 0:
                out.append(pid)
    return out


def read_pid_file_raw(runtime_dir):
    try:
        return json.loads((Path(runtime_dir) / "daemon.pid").read_text(encoding="utf-8"))
    except Exception:
        return None


def remove_own_pid_file(runtime_dir, pid):
    """Borra daemon.pid solo si es de `pid` (un daemon viejo nunca borra el del vigente)."""
    info = read_pid_file_raw(runtime_dir)
    if info and _int_or(info.get("pid"), 0) == int(pid):
        try:
            (Path(runtime_dir) / "daemon.pid").unlink(missing_ok=True)
        except OSError:
            pass


def git_dirty_paths(project_dir, ignore=()):
    """Archivos versionados con cambios (staged o no). Los no versionados no bloquean
    (generate/apply-implementation hacen `git add` con rutas explícitas). None si git falla."""
    res = _git(project_dir, "status", "--porcelain", "--untracked-files=no")
    if res is None:
        return None
    ign = {str(x) for x in ignore}
    out = []
    for line in res.stdout.splitlines():
        path = line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path and path not in ign:
            out.append(path)
    return out


def git_current_branch(project_dir):
    res = _git(project_dir, "rev-parse", "--abbrev-ref", "HEAD")
    return res.stdout.strip() if res else None


def git_local_branch_exists(project_dir, branch):
    res = _git(project_dir, "branch", "--list", branch)
    return bool(res and res.stdout.strip())


def derive_generate_command(agent_command):
    """Plantilla de /generate-implementation derivada de agent_command: reemplaza el
    slash command por `/generate-implementation {name} remote-request:{request_file}`."""
    if not agent_command or "/apply-implementation" not in agent_command:
        return ""
    return re.sub(r"/apply-implementation(\s+\{name\})?",
                  "/generate-implementation {name} remote-request:{request_file}",
                  agent_command, count=1)


def build_template_argv(template, **subs):
    """Divide la plantilla SIN shell y sustituye {placeholders} argumento por argumento
    (los valores nunca se reinterpretan como más argumentos ni como comandos)."""
    argv = shlex.split(template)
    out = []
    for a in argv:
        for k, v in subs.items():
            a = a.replace("{" + k + "}", str(v))
        out.append(a)
    if out:
        resolved = resolve_executable(out[0])
        if resolved:
            out[0] = resolved
    return out


def list_project_implementations(info, statuses=ACTIVE_STATUSES, limit=20):
    """[(nombre, manifiesto)] de las implementaciones del proyecto con esos estados."""
    base = Path(info["project_dir"]) / (info.get("output_path") or ".ia/results") / "implementations"
    out = []
    if not base.is_dir():
        return out
    for mp in sorted(base.glob("*/implementation.yaml")):
        try:
            m = load_yaml_file(mp) or {}
        except Exception:
            continue
        if not isinstance(m, dict):
            continue
        if statuses and m.get("status") not in statuses:
            continue
        out.append((mp.parent.name, m))
        if len(out) >= limit:
            break
    return out


def chunk_html_blocks(blocks, limit=MAX_TG_LEN - 100, sep="\n\n"):
    """Agrupa bloques HTML en mensajes que no superen el límite de Telegram."""
    msgs, cur = [], ""
    for b in blocks:
        if len(b) > limit:
            b = b[: limit - 20] + "\n[…]"
        if cur and len(cur) + len(sep) + len(b) > limit:
            msgs.append(cur)
            cur = b
        else:
            cur = f"{cur}{sep}{b}" if cur else b
    if cur:
        msgs.append(cur)
    return msgs


def _load_env_from_config(args):
    remote_cfg = load_remote_config(args.config)
    if not args.env_file and remote_cfg.get("env_file"):
        cfg_env = Path(remote_cfg["env_file"])
        if cfg_env.exists():
            args.env_file = str(cfg_env.resolve())
    elif args.env_file:
        args.env_file = str(Path(args.env_file).resolve())
    if args.env_prefix == "TELEGRAM_" and remote_cfg.get("env_prefix"):
        args.env_prefix = remote_cfg["env_prefix"]
    return remote_cfg


def cmd_daemon(args):
    action = args.daemon_action
    remote_cfg = _load_env_from_config(args)

    if args.runtime_dir:
        runtime_dir = Path(args.runtime_dir).expanduser().resolve()
        token = None
    else:
        token, _ = parse_credentials(args, require_chat_id=(action == "start"))
        runtime_dir = resolve_runtime_dir(token, "")

    if action == "status":
        info = read_daemon_info(runtime_dir)
        projects = list(load_projects_registry(runtime_dir).values())
        if info:
            print(json.dumps({
                "running": True,
                "runtime_dir": str(runtime_dir),
                **info,
                "projects": projects,
            }, ensure_ascii=False))
        else:
            print(json.dumps({"running": False, "runtime_dir": str(runtime_dir), "projects": projects}, ensure_ascii=False))
        return

    if action == "stop":
        info = read_daemon_info(runtime_dir)
        if not info:
            print(json.dumps({"status": "not_running", "runtime_dir": str(runtime_dir)}, ensure_ascii=False))
            return
        pid = info.get("pid")
        # Detiene el registrado y cualquier duplicado local del mismo runtime dir. Si no
        # termina con SIGTERM (p. ej. bloqueado en getUpdates) se fuerza: un daemon que
        # sobrevive sin daemon.pid deja dos consumidores del bot (HTTP 409 sin fin).
        targets = {int(pid)} if _pid_alive(pid) else set()
        targets.update(local_daemon_pids(runtime_dir))
        for p in targets:
            try:
                os.kill(p, signal.SIGTERM)
            except OSError:
                pass
        deadline = time.time() + 10
        while time.time() < deadline and any(_pid_alive(p) for p in targets):
            time.sleep(0.3)
        forced = []
        for p in targets:
            if _pid_alive(p):
                try:
                    os.kill(p, signal.SIGKILL)
                    forced.append(p)
                except OSError:
                    pass
        (runtime_dir / "daemon.pid").unlink(missing_ok=True)
        print(json.dumps({"status": "stopped", "pid": pid, "stopped": sorted(targets), "forced": forced,
                          "runtime_dir": str(runtime_dir)}, ensure_ascii=False))
        return

    # action == "start"
    if token is None:
        token, _ = parse_credentials(args, require_chat_id=True)
    else:
        parse_credentials(args, require_chat_id=True)

    project_dir = os.path.abspath(os.getcwd())
    impl_name = args.implementation or ""
    state_file = resolve_state_file(runtime_dir, args.state_file)

    if args.dry_run:
        print(json.dumps({
            "status": "dry_run",
            "action": "start",
            "project_name": Path(project_dir).name,
            "implementation": impl_name,
            "runtime_dir": str(runtime_dir),
            "prevent_sleep": bool(remote_cfg.get("prevent_sleep", True)),
        }, ensure_ascii=False))
        return

    runtime_dir.mkdir(parents=True, exist_ok=True)
    # Proyecto conocido para /projects, /new y /run aunque no tenga implementación activa.
    register_known_project(runtime_dir, project_dir, args.config, args.output_path, token)
    with _FileLock(runtime_dir / "daemon.lock"):
        if impl_name:
            proj_key, projects = register_project_in_daemon(
                runtime_dir, project_dir, impl_name, remote_cfg, args.config, args.output_path
            )
        else:
            # Sin implementación: solo deja el daemon escuchando (creación/lanzamiento remotos).
            proj_key, projects = "", load_projects_registry(runtime_dir)

        existing = read_daemon_info(runtime_dir)
        if not existing:
            # Sin daemon.pid pero con un daemon vivo de este bot (p. ej. otro lo borró): se
            # adopta en lugar de arrancar un segundo consumidor de getUpdates.
            orphans = local_daemon_pids(runtime_dir)
            if orphans:
                keep = min(orphans)
                _atomic_write_json(runtime_dir / "daemon.pid", {
                    "pid": keep,
                    "started_at": now_iso(),
                    "token_hash": token_fingerprint(token),
                    "adopted": True,
                })
                for p in orphans:
                    if p != keep:
                        try:
                            os.kill(p, signal.SIGKILL)
                        except OSError:
                            pass
                existing = read_daemon_info(runtime_dir)
        if existing:
            print(json.dumps({
                "status": "already_running",
                "pid": existing.get("pid"),
                "runtime_dir": str(runtime_dir),
                "project_key": proj_key,
                "active_projects": len(projects),
                "log_file": str(runtime_dir / "daemon.log"),
            }, ensure_ascii=False))
            return

        log_path = runtime_dir / "daemon.log"
        child_cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "_daemon-run",
            "--runtime-dir", str(runtime_dir),
            "--state-file", str(state_file),
            "--env-prefix", args.env_prefix,
            "--idle-timeout", str(args.idle_timeout),
        ]
        if args.env_file:
            child_cmd.extend(["--env-file", args.env_file])

        prevent_sleep = remote_cfg.get("prevent_sleep", True)
        if args.no_caffeinate:
            prevent_sleep = False
        if prevent_sleep and sys.platform == "darwin" and shutil.which("caffeinate"):
            child_cmd = ["caffeinate", "-i", "--"] + child_cmd

        with open(log_path, "a", encoding="utf-8") as log_fh:
            log_fh.write(f"\n[{now_iso()}] Iniciando daemon compartido Telegram ({Path(project_dir).name} · {impl_name})...\n")
            proc = subprocess.Popen(
                child_cmd,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=log_fh,
                start_new_session=True,
                close_fds=True,
            )

        info = None
        for _ in range(25):
            time.sleep(0.1)
            info = read_daemon_info(runtime_dir)
            if info:
                break
            if proc.poll() is not None:
                break

    if not info:
        sys.exit(f"[ERROR] El proceso de escucha no pudo iniciarse. Revisa {log_path}")

    print(json.dumps({
        "status": "started",
        "pid": info.get("pid"),
        "runtime_dir": str(runtime_dir),
        "project_key": proj_key,
        "active_projects": len(projects),
        "log_file": str(log_path),
    }, ensure_ascii=False))


def route_free_text_request(active_requests, reply_to_msg_id=None):
    """Enruta texto libre: primero por Reply exacto, luego única pregunta abierta, o reporta ambigüedad."""
    ask_items = [r for r in active_requests.values() if r.get("kind") == "ask"]
    if not ask_items:
        return None, "none"
    if reply_to_msg_id is not None:
        for item in ask_items:
            if item.get("msg_id") == reply_to_msg_id:
                return item, "reply_match"
    if len(ask_items) == 1:
        return ask_items[0], "single_match"
    return ask_items, "ambiguous"


def cmd_daemon_run(args):
    """Bucle persistente del daemon compartido (único consumidor de getUpdates para este bot)."""
    runtime_dir = Path(args.runtime_dir).expanduser().resolve()
    req_dir = runtime_dir / "requests"
    rep_dir = runtime_dir / "replies"
    timed_out_dir = runtime_dir / "timed_out"
    for d in (runtime_dir, req_dir, rep_dir, timed_out_dir):
        d.mkdir(parents=True, exist_ok=True)

    token, chat_ids = parse_credentials(args, require_chat_id=True)
    allowed_set = {str(c) for c in chat_ids}
    target_chat = chat_ids[0]
    state_file = resolve_state_file(runtime_dir, args.state_file)

    pid_file = runtime_dir / "daemon.pid"
    my_pid = os.getpid()
    owner = read_pid_file_raw(runtime_dir) or {}
    owner_pid = _int_or(owner.get("pid"), 0)
    if owner_pid and owner_pid != my_pid and owner_pid in local_daemon_pids(runtime_dir):
        # Ya hay un daemon vivo para este bot: no se arranca un segundo consumidor (HTTP 409).
        print(f"[{now_iso()}] [DAEMON] Ya escucha el daemon pid={owner_pid}; este proceso ({my_pid}) se retira.", flush=True)
        return
    _atomic_write_json(pid_file, {
        "pid": my_pid,
        "started_at": now_iso(),
        "token_hash": token_fingerprint(token),
    })

    stop_event = threading.Event()
    state_lock = threading.Lock()
    active_requests = {}  # req_id -> dict(meta + msg_id + html_text + options_map)
    last_activity = [time.monotonic()]

    def handle_sigterm(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_sigterm)
    signal.signal(signal.SIGINT, handle_sigterm)

    client = TelegramClient(token, state_file=state_file)
    try:
        client.flush_pending_updates()
    except RuntimeError as e:
        print(f"[{now_iso()}] [WARN] No se pudo limpiar offset inicial: {e}", flush=True)
    client.set_my_commands(BOT_COMMANDS)

    def get_project_entry(project_key="", project_dir="", impl_name=""):
        projects = load_projects_registry(runtime_dir)
        if project_key and project_key in projects:
            return projects[project_key]
        if project_dir and impl_name:
            k = make_project_key(project_dir, impl_name)
            if k in projects:
                return projects[k]
        for entry in projects.values():
            if impl_name and entry.get("implementation") == impl_name:
                return entry
        return None

    def update_project_field(project_key, **fields):
        with _FileLock(runtime_dir / "daemon.lock"):
            projects = load_projects_registry(runtime_dir)
            if project_key in projects:
                projects[project_key].update(fields)
                projects[project_key]["updated_at"] = now_iso()
                save_projects_registry(runtime_dir, projects)
                return projects[project_key]
        return None

    def manifest_for_entry(entry):
        if not entry or not entry.get("project_dir") or not entry.get("implementation"):
            return None
        return Path(entry["project_dir"]) / (entry.get("output_path") or ".ia/results") / "implementations" / entry["implementation"] / "implementation.yaml"

    last_launch_error = [""]

    def entry_control(entry):
        """Canal de control efectivo de una entrada registrada (manifiesto > registro)."""
        mp = manifest_for_entry(entry)
        manifest = load_yaml_file(mp) if (mp and mp.exists()) else {}
        return effective_control(manifest, True)

    def spawn_agent(argv, project_dir, label, extra_env=None):
        if not argv or not resolve_executable(argv[0]):
            last_launch_error[0] = "no se encontró el ejecutable del agente (revisa agent_command)"
            print(
                f"[{now_iso()}] [ERROR] No se encontró el ejecutable '{argv[0] if argv else ''}' para "
                f"{label}. Pon la ruta absoluta en agent_command (fixes-config.yaml) o agrega su carpeta a PATH.",
                flush=True,
            )
            return False
        env = agent_env()
        # Las sesiones lanzadas desde Telegram quedan bajo control remoto (ver prompts).
        env[CHANNEL_ENV] = "telegram"
        env.pop(REQUEST_FILE_ENV, None)
        env.update(extra_env or {})
        print(f"[{now_iso()}] [DAEMON] Lanzando sesión ({label}): {shlex.join(argv)}", flush=True)
        try:
            return subprocess.Popen(
                argv,
                cwd=project_dir,
                env=env,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except Exception as e:
            last_launch_error[0] = "falló el lanzamiento (ver log del daemon)"
            print(f"[{now_iso()}] [ERROR] Falló al lanzar agente ({label}): {e}", flush=True)
            return False

    def launch_agent_for_project(entry, mode="continue"):
        last_launch_error[0] = ""
        if not entry:
            last_launch_error[0] = "proyecto no registrado"
            return False
        tpl = entry.get("agent_command") or ""
        impl_name = entry.get("implementation") or ""
        project_dir = entry.get("project_dir") or os.getcwd()
        if not tpl or not impl_name:
            last_launch_error[0] = "no hay agent_command configurado"
            return False
        if entry_control(entry) == "local":
            last_launch_error[0] = (
                f"la implementación está bajo control local; transfiérela con /take "
                f"{entry.get('project_name')} {impl_name}"
            )
            print(f"[{now_iso()}] [DAEMON] No se lanza {entry.get('project_name')} · {impl_name} ({mode}): control local.", flush=True)
            return False
        cmd_str = tpl.format(name=agent_target_name(impl_name, mode), mode=mode)
        argv = agent_argv(cmd_str)
        # Devuelve el Popen (verdadero) para que el redeploy registre el pid del marcador.
        proc = spawn_agent(argv, project_dir, f"{entry.get('project_name')} · {impl_name}, {mode}")
        if proc and mode != REDEPLOY_ACTION:
            write_session_marker(runtime_dir, entry.get("key") or make_project_key(project_dir, impl_name),
                                 project_dir, impl_name, getattr(proc, "pid", 0), "telegram", mode)
        return proc

    redeploy_req_dir = runtime_dir / "redeploy-requests"

    def persist_redeploy_request(meta):
        data = dict(meta)
        data.pop("created_at", None)
        data.setdefault("created_ts", time.time())
        _atomic_write_json(redeploy_req_dir / f"{meta['req_id']}.json", data)

    def drop_redeploy_request(req_id):
        (redeploy_req_dir / f"{req_id}.json").unlink(missing_ok=True)

    def restore_redeploy_requests():
        """Los botones de despliegue fallido sobreviven a reinicios del daemon."""
        if not redeploy_req_dir.exists():
            return
        for f in redeploy_req_dir.glob("*.json"):
            try:
                meta = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                f.unlink(missing_ok=True)
                continue
            if time.time() - float(meta.get("created_ts") or 0) > REDEPLOY_REQUEST_MAX_AGE_SEC or not meta.get("req_id"):
                f.unlink(missing_ok=True)
                continue
            meta["created_at"] = time.monotonic()
            with state_lock:
                active_requests[meta["req_id"]] = meta

    def supersede_redeploy_requests(project_key, kind=REDEPLOY_ACTION):
        """Un aviso nuevo (despliegue fallido o plan listo) reemplaza a los anteriores del mismo proyecto."""
        with state_lock:
            old = [r for r in active_requests.values() if r.get("kind") == kind and r.get("project_key") == project_key]
            for r in old:
                active_requests.pop(r["req_id"], None)
        for r in old:
            drop_redeploy_request(r["req_id"])
            try:
                client.edit_message_text(
                    target_chat, r.get("msg_id"),
                    r.get("html_text", "") + "\n\n<i>Reemplazado por un aviso más reciente.</i>",
                    reply_markup={"inline_keyboard": []},
                )
            except Exception:
                pass

    restore_redeploy_requests()

    discovery_cache = {"ts": 0.0, "items": []}

    def known_projects(force=False):
        if force or (time.monotonic() - discovery_cache["ts"]) > DISCOVERY_CACHE_SEC:
            try:
                discovery_cache["items"] = discover_projects(runtime_dir, token)
            except Exception as e:
                print(f"[{now_iso()}] [WARN] Descubrimiento de proyectos falló: {e}", flush=True)
            discovery_cache["ts"] = time.monotonic()
        return discovery_cache["items"]

    def remote_create_enabled_anywhere():
        return any(p["remote"].get("allow_remote_create") is True for p in known_projects())

    def esc(x):
        return html.escape(str(x))

    def describe_session(sess):
        return f"{sess.get('implementation') or '?'} ({sess.get('mode') or 'sesión'}, {sess.get('channel') or '?'}, desde {sess.get('started_at') or '?'})"

    def check_dirty(info, impl_name=None):
        """Mensaje de error si el árbol tiene cambios versionados (salvo el manifiesto propio)."""
        ignore = []
        if impl_name:
            ignore.append(str(Path(info.get("output_path") or ".ia/results") / "implementations" / impl_name / "implementation.yaml"))
        dirty = git_dirty_paths(info["project_dir"], ignore=ignore)
        if dirty is None:
            return "No se pudo leer el estado de git del proyecto."
        if dirty:
            listed = "\n".join(f"• {p}" for p in dirty[:5]) + (f"\n• … y {len(dirty) - 5} más" if len(dirty) > 5 else "")
            return (f"El árbol de trabajo tiene {len(dirty)} archivo(s) versionado(s) con cambios sin commit:\n{listed}\n"
                    "Haz commit o descártalos en la compu y vuelve a intentarlo.")
        return None

    def run_implementation(info, impl_name, who, source="/run"):
        """Lanza /apply-implementation <nombre> (control remoto) tras validar todo. Devuelve (nivel, título, cuerpo)."""
        pname = info["name"]
        title = format_project_title(f"Iniciar {impl_name}", pname, impl_name)
        if not IMPL_SLUG_RE.match(impl_name or ""):
            return "warn", title, "Nombre de implementación inválido."
        mp = manifest_path_for(info["project_dir"], info.get("output_path"), impl_name)
        if not mp.exists():
            return "warn", title, f"No existe la implementación {impl_name} en {pname}. Usa /projects para ver las disponibles."
        manifest = load_yaml_file(mp) or {}
        st = manifest.get("status")
        if st not in RUNNABLE_STATUSES:
            hint = ""
            if st == "ready_to_release":
                hint = f"\nEstá lista para release: escribe LIBERAR {impl_name} (si el release remoto está permitido) o hazlo en la compu."
            return "warn", title, f"Estado actual: {st}. Solo se lanzan implementaciones planned, in_progress o blocked.{hint}"
        key = make_project_key(info["project_dir"], impl_name)
        in_reg = key in load_projects_registry(runtime_dir)
        if effective_control(manifest, in_reg) == "local":
            return "warn", title, (
                "La implementación está bajo control LOCAL: se administra desde la computadora.\n"
                f"Para administrarla desde aquí: /take {pname} {impl_name}\n"
                f"(o en la compu: /apply-implementation {impl_name} y acepta transferir a remoto)."
            )
        busy = active_sessions(runtime_dir, project_dir=info["project_dir"])
        if busy:
            return "info", title, f"Ya hay una sesión corriendo en {pname}: {describe_session(busy[0])}. No se lanza otra en el mismo árbol de trabajo."
        remote = info["remote"]
        if not remote.get("agent_command"):
            return "warn", title, "El proyecto no tiene implementations.remote.agent_command configurado."
        err = check_dirty(info, impl_name)
        if err:
            return "warn", title, err
        with _FileLock(runtime_dir / "daemon.lock"):
            register_project_in_daemon(runtime_dir, info["project_dir"], impl_name, remote,
                                       info.get("config") or "fixes-config.yaml", info.get("output_path") or ".ia/results")
        entry = get_project_entry(key)
        proc = launch_agent_for_project(entry, mode="continue")
        if not proc:
            return "error", title, f"No se pudo lanzar: {last_launch_error[0] or 'error desconocido'}."
        print(f"[{now_iso()}] [DAEMON] {source} por {who}: {pname} · {impl_name} (pid {proc.pid})", flush=True)
        return "success", title, (
            f"▶️ Sesión de /apply-implementation {impl_name} lanzada (estado previo: {st}).\n"
            "Las decisiones, el presupuesto y el release llegarán por aquí."
        )

    def new_implementation(info, impl_name, description, who):
        pname = info["name"]
        title = format_project_title(f"Nueva implementación {impl_name}", pname)
        remote = info["remote"]
        impl_cfg = info.get("impl_cfg") or {}
        if remote.get("allow_remote_create") is not True:
            return "warn", title, ("La creación remota está desactivada en este proyecto "
                                   "(implementations.remote.allow_remote_create: false). Actívala con /config-telegram en la compu.")
        if not IMPL_SLUG_RE.match(impl_name or ""):
            return "warn", title, "Nombre inválido: usa minúsculas, números y guiones (2 a 49 caracteres, p. ej. pagos-domiciliados)."
        description = (description or "").strip()
        if not description:
            return "warn", title, "Falta la descripción: /new <proyecto> <nombre> <descripción…>"
        if len(description) > MAX_REMOTE_DESCRIPTION:
            return "warn", title, f"La descripción excede {MAX_REMOTE_DESCRIPTION} caracteres ({len(description)})."
        if manifest_path_for(info["project_dir"], info.get("output_path"), impl_name).parent.exists():
            return "warn", title, f"Ya existe la implementación {impl_name} en {pname}. Usa /run {pname} {impl_name}."
        prefix = impl_cfg.get("branch_prefix") or "feature/"
        if git_local_branch_exists(info["project_dir"], f"{prefix}{impl_name}"):
            return "warn", title, f"Ya existe la rama {prefix}{impl_name}; elige otro nombre."
        busy = active_sessions(runtime_dir, project_dir=info["project_dir"])
        if busy:
            return "info", title, f"Ya hay una sesión corriendo en {pname}: {describe_session(busy[0])}. Solo una a la vez por proyecto."
        base = impl_cfg.get("base_branch") or "dev"
        cur = git_current_branch(info["project_dir"])
        if cur != base:
            return "warn", title, (f"El proyecto está en la rama {cur or '?'}; la planeación remota se hace sobre la rama base {base} "
                                   "(el commit del plan va a la rama actual). Cámbiala en la compu o termina la sesión en curso.")
        err = check_dirty(info)
        if err:
            return "warn", title, err
        tpl = remote.get("generate_command") or derive_generate_command(remote.get("agent_command") or "")
        if not tpl:
            return "warn", title, "No hay generate_command ni un agent_command con /apply-implementation {name} del que derivarlo."
        req_dir = runtime_dir / "create-requests"
        req_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(req_dir, 0o700)
        except OSError:
            pass
        for old in req_dir.glob("*.json"):
            try:
                if time.time() - old.stat().st_mtime > CREATE_REQUEST_MAX_AGE_SEC:
                    old.unlink(missing_ok=True)
            except OSError:
                pass
        req_file = req_dir / f"{_digest(info['project_dir'], 10)}-{impl_name}.json"
        _atomic_write_json(req_file, {
            "kind": "generate-implementation",
            "channel": "telegram",
            "project_name": pname,
            "implementation": impl_name,
            "description": description,
            "requested_by": who,
            "requested_at": now_iso(),
        })
        try:
            os.chmod(req_file, 0o600)
        except OSError:
            pass
        argv = build_template_argv(tpl, name=impl_name, request_file=str(req_file), mode="create")
        proc = spawn_agent(argv, info["project_dir"], f"{pname} · {impl_name}, create",
                           extra_env={REQUEST_FILE_ENV: str(req_file)})
        if not proc:
            return "error", title, f"No se pudo lanzar: {last_launch_error[0] or 'error desconocido'}."
        write_session_marker(runtime_dir, make_project_key(info["project_dir"], impl_name), info["project_dir"],
                             impl_name, proc.pid, "telegram", "create")
        print(f"[{now_iso()}] [DAEMON] /new por {who}: {pname} · {impl_name} (pid {proc.pid}, {len(description)} caracteres)", flush=True)
        return "success", title, (
            f"🧭 Planeación lanzada para {impl_name} ({len(description)} caracteres de descripción).\n"
            "Las dudas llegarán aquí como preguntas; al terminar recibirás el plan con [▶ Iniciar implementación]."
        )

    def take_implementation(info, impl_name, who):
        pname = info["name"]
        title = format_project_title(f"Control de {impl_name}", pname, impl_name)
        if not IMPL_SLUG_RE.match(impl_name or ""):
            return "warn", title, "Nombre de implementación inválido."
        mp = manifest_path_for(info["project_dir"], info.get("output_path"), impl_name)
        if not mp.exists():
            return "warn", title, f"No existe la implementación {impl_name} en {pname}."
        manifest = load_yaml_file(mp) or {}
        if manifest.get("status") not in ACTIVE_STATUSES:
            return "warn", title, f"Estado {manifest.get('status')}: ya no hay nada que administrar."
        key = make_project_key(info["project_dir"], impl_name)
        in_reg = key in load_projects_registry(runtime_dir)
        if manifest.get("control") == "remote":
            return "info", title, f"Ya está bajo control remoto. Siguiente paso: /run {pname} {impl_name}"
        local = [x for x in active_sessions(runtime_dir, project_dir=info["project_dir"]) if x.get("channel") == "local"]
        if local:
            return "warn", title, (f"Hay una sesión local corriendo ({describe_session(local[0])}). "
                                   "Espera a que termine o ciérrala en la compu antes de tomar el control.")
        set_manifest_control(mp, "remote", f"telegram:{who}", "transferencia con /take")
        # Commit solo del manifiesto (git commit --only) para no dejar el árbol sucio y bloquear /run.
        rel = os.path.relpath(mp, info["project_dir"])
        committed = _git(info["project_dir"], "commit", "--only", "-m",
                         f"chore(impl): control remoto de {impl_name} (/take)",
                         "-m", f"Implementation: {impl_name}", "--", rel, timeout=60) is not None
        with _FileLock(runtime_dir / "daemon.lock"):
            register_project_in_daemon(runtime_dir, info["project_dir"], impl_name, info["remote"],
                                       info.get("config") or "fixes-config.yaml", info.get("output_path") or ".ia/results")
        print(f"[{now_iso()}] [DAEMON] /take por {who}: {info['name']} · {impl_name} → remote (antes: {effective_control(manifest, in_reg)})", flush=True)
        return "success", title, (
            "📲 Control transferido a Telegram (control: remote, registrado en el manifiesto"
            + ("; commit del manifiesto hecho" if committed else "; no se pudo hacer commit del manifiesto, el agente lo incluirá en el siguiente") + ").\n"
            f"Siguiente paso: /run {pname} {impl_name}"
        )

    def format_projects():
        projects = known_projects(force=True)
        if not projects:
            return format_message("info", "Proyectos conocidos (0)", "Ningún proyecto de esta máquina tiene remote.enabled con este bot.",
                                  footer="En la compu: /config-telegram o telegram-bridge daemon start dentro del proyecto.")
        registry = load_projects_registry(runtime_dir)
        blocks = []
        for info in projects:
            create = "✅ creación remota" if info["remote"].get("allow_remote_create") is True else "🔒 sin creación remota"
            release = "release remoto ✅" if info["remote"].get("allow_remote_release") else "release solo en la compu"
            lines = [f"<b>{esc(info['name'])}</b> · {create} · {release}"]
            for sess in active_sessions(runtime_dir, project_dir=info["project_dir"]):
                lines.append(f"  ⏳ sesión en curso: {esc(describe_session(sess))}")
            impls = list_project_implementations(info)
            if not impls:
                lines.append("  (sin implementaciones activas)")
            for name, m in impls:
                ctl = effective_control(m, make_project_key(info["project_dir"], name) in registry)
                prog = m.get("progress") or {}
                lines.append(f"  • {esc(name)} — {esc(m.get('status'))} {esc(prog.get('implemented', '?'))}/{esc(prog.get('total', '?'))} · control {ctl}")
            blocks.append("\n".join(lines))
        return "\n\n".join([f"📁 <b>Proyectos conocidos ({len(projects)})</b>"] + blocks + ["<i>/help muestra comandos y sugerencias.</i>"])

    HELP_COMMANDS = [
        ("/help [proyecto]", "esta ayuda con sugerencias de próximas ejecuciones"),
        ("/projects", "proyectos conocidos, implementaciones activas y su canal de control"),
        ("/status", "detalle de las implementaciones registradas en la escucha"),
        ("/new &lt;proyecto&gt; &lt;nombre&gt; &lt;descripción…&gt;", "planifica una implementación nueva (requiere allow_remote_create, rama base y árbol limpio)"),
        ("/run &lt;proyecto&gt; &lt;nombre&gt;", "inicia o continúa una implementación planned/in_progress/blocked con control remoto"),
        ("/take &lt;proyecto&gt; &lt;nombre&gt;", "transfiere el control de una implementación local a Telegram"),
        ("/pause [proyecto]", "pausa los relanzamientos automáticos"),
        ("/resume [proyecto]", "retira la pausa"),
        ("/stop", "detiene el proceso de escucha"),
        ("LIBERAR &lt;nombre&gt;", "confirma el release a producción (texto exacto; requiere allow_remote_release)"),
        ("Botones", "▶ siguiente sesión / ⏸ pausar (presupuesto), 🛠 corregir y relanzar (despliegue fallido), ▶ iniciar implementación (plan listo); Reply con texto libre responde decisiones"),
    ]

    def build_suggestions(flt=""):
        """[(prioridad, html, (info, impl) o None)] a partir del estado real de cada proyecto."""
        registry = load_projects_registry(runtime_dir)
        with state_lock:
            waiting_asks = {(r.get("project_dir"), r.get("implementation")) for r in active_requests.values() if r.get("kind") == "ask"}
        out = []
        for info in known_projects(force=True):
            if flt and info["name"].lower() != flt.lower():
                continue
            pname = info["name"]
            remote = info["remote"]
            sessions = active_sessions(runtime_dir, project_dir=info["project_dir"])
            busy_impls = {s.get("implementation") for s in sessions}
            impls = list_project_implementations(info)
            for name, m in impls:
                st = m.get("status")
                ctl = effective_control(m, make_project_key(info["project_dir"], name) in registry)
                tag = f"<b>{esc(pname)} · {esc(name)}</b>"
                pend = m.get("pending_decision") if isinstance(m.get("pending_decision"), dict) else None
                if ctl == "local":
                    out.append((5, f"🖥 {tag} ({esc(st)}): control local, se gestiona desde la computadora. Para traerla aquí: <code>/take {esc(pname)} {esc(name)}</code>", None))
                    continue
                if name in busy_impls:
                    out.append((4, f"⏳ {tag}: sesión en curso; espera sus avisos.", None))
                    continue
                if pend and pend.get("status") == "waiting":
                    q = str(pend.get("question") or "")[:160]
                    where = "Responde el mensaje de la pregunta (botón o Reply)" if (info["project_dir"], name) in waiting_asks else f"Al resolverla: <code>/run {esc(pname)} {esc(name)}</code>"
                    out.append((0, f"⏸ {tag}: decisión pendiente — <i>{esc(q)}</i>\n{where}", None))
                    continue
                if st == "ready_to_release":
                    if deploy_failed_in_manifest(m):
                        out.append((1, f"🚨 {tag}: despliegue fallido. Usa el botón [🛠 Corregir y relanzar] del aviso o en la compu <code>/apply-implementation {esc(name)} redeploy</code>", None))
                    elif remote.get("allow_remote_release"):
                        out.append((1, f"🚀 {tag}: lista para release. Escribe <code>LIBERAR {esc(name)}</code>", None))
                    else:
                        out.append((1, f"🚀 {tag}: lista para release; el release remoto está desactivado, hazlo en la compu: <code>/apply-implementation {esc(name)} release</code>", None))
                    continue
                if st in RUNNABLE_STATUSES:
                    prio = 2 if st in ("in_progress", "blocked") else 3
                    prog = m.get("progress") or {}
                    out.append((prio, f"▶️ {tag} ({esc(st)} {esc(prog.get('implemented', '?'))}/{esc(prog.get('total', '?'))}): <code>/run {esc(pname)} {esc(name)}</code>", (info, name)))
            if not impls and remote.get("allow_remote_create") is True and not sessions:
                out.append((6, f"🆕 <b>{esc(pname)}</b>: sin implementaciones activas. <code>/new {esc(pname)} nombre-corto descripción de la funcionalidad</code>", None))
        out.sort(key=lambda x: x[0])
        return out

    def send_help(chat_id, flt=""):
        if flt:
            _, err = resolve_project_by_name(known_projects(force=True), flt)
            if err:
                client.send_message(chat_id, format_message("warn", "Ayuda", err))
                return
        head = "🤖 <b>Comandos disponibles</b>\n" + "\n".join(f"• <code>{c}</code> — {d}" for c, d in HELP_COMMANDS)
        suggestions = build_suggestions(flt)
        blocks = [head, "💡 <b>Sugerencias de próximas ejecuciones" + (f" ({esc(flt)})" if flt else "") + "</b>"]
        if not suggestions:
            blocks.append("<i>No hay nada pendiente en los proyectos conocidos.</i>")
        blocks.extend(s[1] for s in suggestions)
        msgs = chunk_html_blocks(blocks)
        # Botones solo para acciones seguras (/run); nunca para LIBERAR ni redeploy.
        targets = {}
        opts = []
        for _, _, tgt in suggestions:
            if tgt and len(opts) < 6:
                k = f"r{len(opts)}"
                targets[k] = {"project": tgt[0]["name"], "implementation": tgt[1]}
                opts.append((k, f"▶ /run {tgt[0]['name']} {tgt[1]}"))
        req_id = secrets.token_hex(4)
        for i, m in enumerate(msgs):
            last = i == len(msgs) - 1
            markup = build_inline_keyboard(req_id, opts) if (last and opts) else None
            sent = client.send_message(chat_id, m, reply_markup=markup)
            if last and opts:
                with state_lock:
                    active_requests[req_id] = {
                        "kind": SUGGEST_KIND, "req_id": req_id, "project_key": "", "project_dir": "",
                        "project_name": "", "implementation": "", "msg_id": (sent or {}).get("message_id"),
                        "html_text": m, "options_map": dict(opts), "targets": targets,
                        "created_at": time.monotonic(),
                    }

    def format_all_status():
        projects = load_projects_registry(runtime_dir)
        if not projects:
            return format_message("info", "Escucha activa", "No hay proyectos registrados actualmente.")
        blocks = []
        for entry in projects.values():
            pname = entry.get("project_name", "?")
            impl_n = entry.get("implementation", "?")
            mp = manifest_for_entry(entry)
            paused_tag = " [PAUSADO]" if entry.get("paused") else ""
            if redeploy_in_progress(runtime_dir, entry.get("key") or make_project_key(entry.get("project_dir") or "", impl_n)):
                paused_tag += " [CORRIGIENDO DESPLIEGUE]"
            if mp and mp.exists():
                s, _ = summarize_manifest(load_yaml_file(mp), impl_n)
                blocks.append(f"• {pname} · {impl_n}{paused_tag}\n{s}")
            else:
                blocks.append(f"• {pname} · {impl_n}{paused_tag}\n(Sin manifiesto todavía)")
        with state_lock:
            n_pending = sum(1 for r in active_requests.values() if r.get("kind") == "ask")
        footer = f"Decisiones pendientes: {n_pending} · Comandos: /help, /projects, /run, /new, /take, /pause, /resume, /stop"
        return format_message("info", f"Implementaciones activas ({len(projects)})", "\n\n".join(blocks), footer=footer)

    def dispatch_requests_loop():
        while not stop_event.is_set():
            try:
                for req_file in sorted(req_dir.glob("*.json")):
                    try:
                        payload = json.loads(req_file.read_text(encoding="utf-8"))
                        req_file.unlink(missing_ok=True)
                    except Exception:
                        continue

                    req_id = payload.get("req_id") or secrets.token_hex(4)
                    kind = payload.get("kind", "ask")
                    project_dir = payload.get("project_dir") or ""
                    project_name = payload.get("project_name") or (Path(project_dir).name if project_dir else "proyecto")
                    impl_name = payload.get("implementation") or ""
                    project_key = payload.get("project_key") or make_project_key(project_dir, impl_name)
                    entry = get_project_entry(project_key, project_dir, impl_name)

                    if kind == "budget":
                        opts = []
                        if entry and entry.get("agent_command"):
                            started = int(entry.get("sessions_started", 0))
                            max_s = int(entry.get("max_remote_sessions", 3))
                            if started < max_s:
                                opts = [
                                    ("continue", "▶ Iniciar siguiente sesión"),
                                    ("pause", "⏸ Pausar este proyecto"),
                                ]
                            else:
                                opts = [
                                    ("extra", "➕ Permitir 1 sesión más"),
                                    ("pause", "⏸ Detener aquí"),
                                ]
                        title = format_project_title(
                            payload.get("title") or f"Presupuesto agotado: {impl_name}",
                            project_name, impl_name,
                        )
                        msg_html = format_message(
                            "budget",
                            title,
                            payload.get("question") or "",
                            footer=payload.get("footer") or (
                                "Pulsa para lanzar una nueva sesión limpia o pausar."
                                if opts else
                                "Abre un chat nuevo y ejecuta /apply-implementation para continuar."
                            ),
                        )
                        markup = build_inline_keyboard(req_id, opts, url=payload.get("url"), url_label=payload.get("url_label", "Ver en GitHub"))
                        sent = client.send_message(target_chat, msg_html, reply_markup=markup)
                        if opts:
                            with state_lock:
                                active_requests[req_id] = {
                                    "kind": "budget",
                                    "req_id": req_id,
                                    "project_key": project_key,
                                    "project_dir": project_dir,
                                    "project_name": project_name,
                                    "output_path": payload.get("output_path") or ".ia/results",
                                    "implementation": impl_name,
                                    "msg_id": sent.get("message_id"),
                                    "html_text": msg_html,
                                    "options_map": dict(opts),
                                    "created_at": time.monotonic(),
                                }
                        last_activity[0] = time.monotonic()
                        continue

                    if kind == REDEPLOY_ACTION:
                        mp = manifest_for_entry(entry) if entry else None
                        manifest = load_yaml_file(mp) if (mp and mp.exists()) else {}
                        attempts = redeploy_attempts(entry, manifest)
                        max_att = _int_or((entry or {}).get("max_redeploy_attempts"), DEFAULT_MAX_REDEPLOY_ATTEMPTS)
                        local_cmd = f"/apply-implementation {impl_name} redeploy"
                        can_launch = bool(entry and entry.get("agent_command"))
                        opts = redeploy_options(attempts, max_att) if can_launch else []
                        if opts:
                            footer = (
                                "🛠 Corregir y relanzar: un agente diagnostica la falla, la corrige en "
                                f"hotfix/{impl_name}-deploy, valida y te pide confirmación aquí antes de subir "
                                f"a producción (intento {attempts + 1}/{max_att})."
                            )
                        elif can_launch:
                            footer = f"Se alcanzó el tope de {max_att} intentos remotos de corrección. Revísalo desde la compu: {local_cmd}"
                        else:
                            footer = f"No hay agent_command para lanzar la corrección. Desde la compu: {local_cmd}"
                        if payload.get("footer"):
                            footer = f"{payload['footer']}\n{footer}"
                        title = format_project_title(
                            payload.get("title") or f"Despliegue fallido: {impl_name}",
                            project_name, impl_name,
                        )
                        msg_html = format_message("error", title, payload.get("question") or "", footer=footer)
                        if opts:
                            supersede_redeploy_requests(project_key)
                        markup = build_inline_keyboard(req_id, opts, url=payload.get("url"), url_label=payload.get("url_label", "Ver en GitHub"))
                        sent = client.send_message(target_chat, msg_html, reply_markup=markup)
                        if opts:
                            meta = {
                                "kind": REDEPLOY_ACTION,
                                "req_id": req_id,
                                "project_key": project_key,
                                "project_dir": project_dir,
                                "project_name": project_name,
                                "output_path": payload.get("output_path") or ".ia/results",
                                "implementation": impl_name,
                                "msg_id": sent.get("message_id"),
                                "html_text": msg_html,
                                "options_map": dict(opts),
                                "created_at": time.monotonic(),
                            }
                            with state_lock:
                                active_requests[req_id] = meta
                            persist_redeploy_request(meta)
                        last_activity[0] = time.monotonic()
                        continue

                    if kind == START_IMPL_ACTION:
                        # Plan listo (generate-implementation remoto): [▶ Iniciar implementación] / [⏸ Dejar planificada].
                        footer = payload.get("footer") or ""
                        hint = f"También: /run {project_name} {impl_name}"
                        footer = f"{footer}\n{hint}" if footer else hint
                        title = format_project_title(payload.get("title") or f"Plan listo: {impl_name}", project_name, impl_name)
                        msg_html = format_message(payload.get("level") or "success", title, payload.get("question") or "", footer=footer)
                        opts = list(START_IMPL_OPTIONS)
                        supersede_redeploy_requests(project_key, kind=START_IMPL_ACTION)
                        markup = build_inline_keyboard(req_id, opts, url=payload.get("url"), url_label=payload.get("url_label", "Ver en GitHub"))
                        sent = client.send_message(target_chat, msg_html, reply_markup=markup)
                        meta = {
                            "kind": START_IMPL_ACTION,
                            "req_id": req_id,
                            "project_key": project_key,
                            "project_dir": project_dir,
                            "project_name": project_name,
                            "output_path": payload.get("output_path") or ".ia/results",
                            "implementation": impl_name,
                            "msg_id": sent.get("message_id"),
                            "html_text": msg_html,
                            "options_map": dict(opts),
                            "created_at": time.monotonic(),
                        }
                        with state_lock:
                            active_requests[req_id] = meta
                        persist_redeploy_request(meta)
                        print(f"[{now_iso()}] [DAEMON] Plan listo con botón de inicio: {project_name} · {impl_name}", flush=True)
                        last_activity[0] = time.monotonic()
                        continue

                    # kind == "ask"
                    raw_opts = payload.get("options") or []
                    opts = [(o["key"], o["label"]) for o in raw_opts if isinstance(o, dict)]
                    title = format_project_title(
                        payload.get("title") or f"Decisión requerida — {impl_name}",
                        project_name, impl_name,
                    )
                    msg_html = format_message(
                        payload.get("level", "decision"),
                        title,
                        payload.get("question") or "",
                        footer=payload.get("footer") or "Pulsa un botón o haz Reply con texto libre a este mensaje.",
                    )
                    markup = build_inline_keyboard(req_id, opts, url=payload.get("url"), url_label=payload.get("url_label", "Ver en GitHub"))
                    sent = client.send_message(target_chat, msg_html, reply_markup=markup)
                    with state_lock:
                        active_requests[req_id] = {
                            "kind": "ask",
                            "req_id": req_id,
                            "project_key": project_key,
                            "project_dir": project_dir,
                            "project_name": project_name,
                            "output_path": payload.get("output_path") or ".ia/results",
                            "implementation": impl_name,
                            "fix_hash": payload.get("fix_hash") or "",
                            "question": payload.get("question") or "",
                            "msg_id": sent.get("message_id"),
                            "html_text": msg_html,
                            "options_map": dict(opts),
                            "created_at": time.monotonic(),
                        }
                    last_activity[0] = time.monotonic()
            except Exception as e:
                print(f"[{now_iso()}] [WARN] Error despachando IPC: {e}", flush=True)
            time.sleep(0.3)

    worker = threading.Thread(target=dispatch_requests_loop, daemon=True)
    worker.start()

    print(f"[{now_iso()}] [DAEMON] Escuchando Telegram compartido (pid={os.getpid()}, dir={runtime_dir})", flush=True)

    def complete_request(req_meta, result):
        req_id = req_meta["req_id"]
        kind = req_meta["kind"]
        project_key = req_meta.get("project_key") or ""
        project_dir = req_meta.get("project_dir") or ""
        impl_name = req_meta.get("implementation") or ""
        entry = get_project_entry(project_key, project_dir, impl_name)
        choice = result.get("choice")
        chosen_text = result.get("text") or result.get("label") or choice

        if kind == "budget":
            if choice in ("continue", "extra"):
                if entry:
                    prev_s = int(entry.get("sessions_started", 0))
                    new_s = prev_s if choice == "extra" else (prev_s + 1)
                    if choice == "extra":
                        new_max = max(int(entry.get("max_remote_sessions", 3)), prev_s + 1)
                        entry = update_project_field(project_key, sessions_started=prev_s + 1, max_remote_sessions=new_max, paused=False) or entry
                    else:
                        entry = update_project_field(project_key, sessions_started=new_s, paused=False) or entry
                launched = launch_agent_for_project(entry, mode="continue")
                suffix = (
                    "\n\n▶️ <b>Iniciando siguiente sesión…</b>"
                    if launched else
                    f"\n\n⚠️ <i>No se relanzó: {html.escape(last_launch_error[0] or 'no hay agent_command configurado')}.</i>"
                )
            else:
                if project_key:
                    update_project_field(project_key, paused=True)
                suffix = "\n\n⏸️ <i>Proyecto pausado por el desarrollador.</i>"
            client.edit_message_text(
                target_chat, req_meta["msg_id"],
                req_meta["html_text"] + suffix,
                reply_markup={"inline_keyboard": []},
            )
            return

        if kind == INTERRUPTED_KIND:
            local_cmd = f"/apply-implementation {impl_name}"
            if choice != "recover":
                if project_key:
                    update_project_field(project_key, paused=True)
                suffix = f"\n\n⏸️ <i>Queda para revisarlo en la compu: {html.escape(local_cmd)}</i>"
            elif not entry:
                suffix = "\n\n⚠️ <i>El proyecto ya no está registrado en la escucha. Desde la compu: " + html.escape(local_cmd) + "</i>"
            elif entry_control(entry) == "local":
                suffix = "\n\n🖥 <i>La implementación está bajo control local; revísala en la compu.</i>"
            elif active_sessions(runtime_dir, project_dir=project_dir):
                suffix = "\n\n⚠️ <i>Ya hay otra sesión viva en ese proyecto; no se relanza.</i>"
            else:
                stash_note = ""
                dirty = git_dirty_paths(project_dir)
                untracked = git_untracked_paths(project_dir)
                if dirty is None:
                    suffix = "\n\n⚠️ <i>No se pudo leer git en el proyecto; revísalo en la compu.</i>"
                    client.edit_message_text(target_chat, req_meta["msg_id"], req_meta["html_text"] + suffix,
                                             reply_markup={"inline_keyboard": []})
                    return
                if dirty or untracked:
                    ok, detail = stash_interrupted_work(project_dir, impl_name)
                    if not ok:
                        suffix = f"\n\n⚠️ <i>No se pudo guardar lo hecho ({html.escape(detail)}); revísalo en la compu.</i>"
                        client.edit_message_text(target_chat, req_meta["msg_id"], req_meta["html_text"] + suffix,
                                                 reply_markup={"inline_keyboard": []})
                        return
                    stash_note = f"\n💾 <i>Guardado en stash: {html.escape(detail)}</i>"
                    print(f"[{now_iso()}] [DAEMON] Stash de sesión interrumpida en {project_dir}: {detail}", flush=True)
                # Relanzar es una decisión explícita del desarrollador: cuenta como sesión extra.
                prev_s = int(entry.get("sessions_started", 0))
                new_max = max(int(entry.get("max_remote_sessions", 3)), prev_s + 1)
                entry = update_project_field(project_key, sessions_started=prev_s + 1,
                                             max_remote_sessions=new_max, paused=False) or entry
                launched = launch_agent_for_project(entry, mode="continue")
                suffix = stash_note + (
                    "\n\n▶️ <b>Relanzando la sesión…</b>"
                    if launched else
                    f"\n\n⚠️ <i>No se relanzó: {html.escape(last_launch_error[0] or 'sin agent_command')}.</i>"
                )
            client.edit_message_text(
                target_chat, req_meta["msg_id"],
                req_meta["html_text"] + suffix,
                reply_markup={"inline_keyboard": []},
            )
            return

        if kind == REDEPLOY_ACTION:
            local_cmd = f"/apply-implementation {impl_name} redeploy"
            if choice != "redeploy":
                suffix = f"\n\n⏸️ <i>Queda para revisarlo en la compu: {html.escape(local_cmd)}</i>"
            elif not entry:
                suffix = (
                    "\n\n⚠️ <i>El proyecto ya no está registrado en la escucha. Desde la compu: "
                    f"{html.escape(local_cmd)}</i>"
                )
            elif not entry.get("allow_remote_release"):
                suffix = (
                    "\n\n🔒 <i>El release remoto está desactivado (allow_remote_release: false). "
                    f"Corrige y relanza desde la compu: {html.escape(local_cmd)}</i>"
                )
            elif entry_control(entry) == "local":
                suffix = (
                    "\n\n🖥 <i>La implementación está bajo control local. Corrige desde la compu "
                    f"({html.escape(local_cmd)}) o transfiérela con /take {html.escape(entry.get('project_name', ''))} {html.escape(impl_name)}.</i>"
                )
            else:
                mp = manifest_for_entry(entry)
                manifest = load_yaml_file(mp) if (mp and mp.exists()) else {}
                st = manifest.get("status") if isinstance(manifest, dict) else None
                running = redeploy_in_progress(runtime_dir, project_key)
                attempts = redeploy_attempts(entry, manifest)
                max_att = _int_or(entry.get("max_redeploy_attempts"), DEFAULT_MAX_REDEPLOY_ATTEMPTS)
                if running:
                    # Pulsación repetida con una corrección en curso: no se lanza otra; el botón sigue activo.
                    with state_lock:
                        active_requests[req_id] = req_meta
                    client.send_message(target_chat, format_message(
                        "info",
                        format_project_title("Corrección en curso", req_meta.get("project_name", ""), impl_name),
                        f"Ya hay un agente corrigiendo el despliegue (intento {running.get('attempt', '?')}, "
                        f"desde {running.get('started_at', '?')}). No se lanza otro.",
                    ))
                    return
                if st == "released":
                    suffix = "\n\n✅ <i>La implementación ya está liberada; no hay nada que relanzar.</i>"
                elif _pyyaml is not None and manifest and not deploy_failed_in_manifest(manifest):
                    suffix = (
                        f"\n\nℹ️ <i>El manifiesto ya no registra un despliegue fallido (estado: {html.escape(str(st))}); "
                        "no se lanzó nada.</i>"
                    )
                elif attempts >= max_att:
                    suffix = (
                        f"\n\n🛑 <i>Se alcanzó el tope de {max_att} intentos remotos de corrección. "
                        f"Revísalo desde la compu: {html.escape(local_cmd)}</i>"
                    )
                else:
                    proc = launch_agent_for_project(entry, mode=REDEPLOY_ACTION)
                    if proc:
                        write_redeploy_marker(runtime_dir, project_key, getattr(proc, "pid", 0), attempts + 1)
                        update_project_field(
                            project_key,
                            redeploy_launches=_int_or(entry.get("redeploy_launches"), 0) + 1,
                            paused=False,
                        )
                        suffix = (
                            f"\n\n🛠 <b>Agente de corrección lanzado (intento {attempts + 1}/{max_att}).</b>\n"
                            "<i>Te pedirá confirmación aquí antes de integrar y subir a producción.</i>"
                        )
                    else:
                        suffix = (
                            "\n\n⚠️ <i>No se pudo lanzar el agente (revisa agent_command y el log del daemon). "
                            f"Desde la compu: {html.escape(local_cmd)}</i>"
                        )
            drop_redeploy_request(req_id)
            client.edit_message_text(
                target_chat, req_meta["msg_id"],
                req_meta["html_text"] + suffix,
                reply_markup={"inline_keyboard": []},
            )
            return

        if kind in (START_IMPL_ACTION, SUGGEST_KIND):
            who = result.get("answered_by") or "telegram"
            if kind == START_IMPL_ACTION:
                drop_redeploy_request(req_id)
                if choice != "start":
                    client.edit_message_text(
                        target_chat, req_meta["msg_id"],
                        req_meta["html_text"] + f"\n\n⏸️ <i>Queda planificada. Cuando quieras: /run {html.escape(req_meta.get('project_name', ''))} {html.escape(impl_name)}</i>",
                        reply_markup={"inline_keyboard": []},
                    )
                    return
                info = next((p for p in known_projects(force=True)
                             if os.path.abspath(p["project_dir"]) == os.path.abspath(project_dir or "")), None)
                target_impl = impl_name
            else:
                tgt = (req_meta.get("targets") or {}).get(choice) or {}
                info, _ = resolve_project_by_name(known_projects(force=True), tgt.get("project", ""))
                target_impl = tgt.get("implementation", "")
            if not info:
                level, title, body = "warn", "No se lanzó", "El proyecto ya no está entre los conocidos (remote.enabled con este bot)."
            else:
                level, title, body = run_implementation(info, target_impl, who, source="botón")
            client.edit_message_text(target_chat, req_meta["msg_id"], req_meta["html_text"], reply_markup={"inline_keyboard": []})
            client.send_message(target_chat, format_message(level, title, body))
            return

        # kind == "ask"
        timed_out_flag = timed_out_dir / f"{req_id}.flag"
        caller_gone = timed_out_flag.exists()

        if not caller_gone:
            _atomic_write_json(rep_dir / f"{req_id}.json", result)
            client.edit_message_text(
                target_chat, req_meta["msg_id"],
                req_meta["html_text"] + f"\n\n✅ <b>Decisión registrada:</b> {html.escape(str(chosen_text))}",
                reply_markup={"inline_keyboard": []},
            )
            return

        timed_out_flag.unlink(missing_ok=True)
        if choice == "pause":
            if project_key:
                update_project_field(project_key, paused=True)
            client.edit_message_text(
                target_chat, req_meta["msg_id"],
                req_meta["html_text"] + "\n\n⏸️ <i>Proyecto pausado por el desarrollador.</i>",
                reply_markup={"inline_keyboard": []},
            )
            return

        mpath = manifest_for_entry(entry) if entry else (
            Path(project_dir) / (req_meta.get("output_path") or ".ia/results") / "implementations" / impl_name / "implementation.yaml"
            if project_dir and impl_name else None
        )
        if mpath and mpath.exists():
            save_decision_to_manifest(mpath, {
                "at": result["answered_at"],
                "by": result["answered_by"],
                "channel": "telegram",
                "fix_hash": req_meta.get("fix_hash") or None,
                "question": req_meta.get("question") or "",
                "decision": chosen_text,
            })

        is_paused = bool(entry.get("paused")) if entry else False
        relaunched = launch_agent_for_project(entry, mode="continue") if (entry and not is_paused) else False
        suffix = (
            f"\n\n✅ <b>Decisión guardada:</b> {html.escape(str(chosen_text))}\n🔄 Reanudando implementación…"
            if relaunched else
            f"\n\n✅ <b>Decisión guardada en implementation.yaml:</b> {html.escape(str(chosen_text))}\n"
            f"<i>Continúa con /run {html.escape(req_meta.get('project_name', ''))} {html.escape(impl_name)} "
            f"(o en la compu: /apply-implementation {html.escape(impl_name)}).</i>"
        )
        client.edit_message_text(
            target_chat, req_meta["msg_id"],
            req_meta["html_text"] + suffix,
            reply_markup={"inline_keyboard": []},
        )

    stall_alerted = set()          # marcadores de sesión ya avisados como atascados
    conflict_state = {"since": 0.0, "alerted": 0.0}

    def _fmt_paths(paths, limit=8):
        more = f"\n… y {len(paths) - limit} más" if len(paths) > limit else ""
        return "\n".join(f"• {p}" for p in paths[:limit]) + more

    def review_ended_sessions():
        """Sesiones del daemon que terminaron: si no avisaron nada o dejaron el árbol sucio,
        se reporta con botones (guardar en stash y relanzar / revisar en la compu)."""
        active_sessions(runtime_dir)  # mueve a sessions-ended los marcadores muertos
        ended_dir = runtime_dir / ENDED_SESSIONS_DIR
        if not ended_dir.exists():
            return
        for f in sorted(ended_dir.glob("*.json")):
            try:
                info = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                f.unlink(missing_ok=True)
                continue
            f.unlink(missing_ok=True)
            key = info.get("project_key") or ""
            pdir = info.get("project_dir") or key.split("::", 1)[0]
            impl = info.get("implementation") or (key.split("::", 1)[1] if "::" in key else "")
            started = float(info.get("started_ts") or 0)
            entry = get_project_entry(key, pdir, impl)
            mp = manifest_for_entry(entry) if entry else manifest_path_for(pdir, ".ia/results", impl)
            manifest = load_yaml_file(mp) if (mp and Path(mp).exists()) else {}
            manifest = manifest if isinstance(manifest, dict) else {}
            status = manifest.get("status")
            pend = manifest.get("pending_decision") or {}
            waiting = isinstance(pend, dict) and pend.get("status") == "waiting"
            dirty = git_dirty_paths(pdir) or []
            untracked = git_untracked_paths(pdir)
            noticed = last_session_notice_ts(runtime_dir, key) >= started > 0
            if not dirty and (noticed or waiting or status in QUIET_END_STATUSES):
                print(f"[{now_iso()}] [DAEMON] Sesión terminada con aviso: {key} (pid {info.get('pid')}).", flush=True)
                continue
            last_ts, last_desc = git_last_commit(pdir)
            done = (manifest.get("progress") or {}) if isinstance(manifest.get("progress"), dict) else {}
            lines = [
                f"La sesión remota (pid {info.get('pid')}, iniciada {info.get('started_at', '')}) "
                "terminó SIN AVISAR" + (" y dejó cambios sin commit." if (dirty or untracked) else "."),
                f"Avance: {done.get('implemented', '?')}/{done.get('total', '?')} · estado: {status}",
            ]
            if last_desc:
                lines.append(f"Último commit: {last_desc[:120]}")
            if dirty:
                lines.append("Archivos modificados:\n" + _fmt_paths(dirty))
            if untracked:
                lines.append("Archivos nuevos sin versionar:\n" + _fmt_paths(untracked, 5))
            lines.append("Causas típicas: subagente cortado por el CLI, límite de uso o error del agente. "
                         "Revisa el log del daemon para el detalle.")
            opts = INTERRUPTED_OPTIONS_DIRTY if (dirty or untracked) else INTERRUPTED_OPTIONS_CLEAN
            req_id = secrets.token_hex(4)
            title = format_project_title(f"Sesión interrumpida: {impl}", Path(pdir).name, impl)
            msg_html = format_message("error", title, "\n".join(lines),
                                      footer="Elige qué hacer; nada se descarta (el stash se recupera con git stash pop).")
            markup = build_inline_keyboard(req_id, opts)
            try:
                sent = client.send_message(target_chat, msg_html, reply_markup=markup)
            except Exception as e:
                print(f"[{now_iso()}] [WARN] No se pudo avisar la sesión interrumpida de {key}: {e}", flush=True)
                continue
            with state_lock:
                active_requests[req_id] = {
                    "kind": INTERRUPTED_KIND,
                    "req_id": req_id,
                    "project_key": key,
                    "project_dir": pdir,
                    "project_name": Path(pdir).name,
                    "implementation": impl,
                    "msg_id": sent.get("message_id"),
                    "html_text": msg_html,
                    "options_map": dict(opts),
                    "created_at": time.monotonic(),
                }
            print(f"[{now_iso()}] [DAEMON] Sesión interrumpida reportada: {key} (sucio={len(dirty)}, nuevos={len(untracked)}).", flush=True)

    def review_stalled_sessions():
        """Sesión del daemon viva pero sin commits ni cambios del manifiesto en STALL_ALERT_SEC."""
        now_ts = time.time()
        for info in active_sessions(runtime_dir):
            if _int_or(info.get("pid"), 0) <= 0 or info.get("channel") != "telegram":
                continue
            key = info.get("project_key") or ""
            marker_id = f"{key}:{info.get('pid')}"
            if marker_id in stall_alerted:
                continue
            pdir = info.get("project_dir") or key.split("::", 1)[0]
            impl = info.get("implementation") or ""
            entry = get_project_entry(key, pdir, impl)
            mp = manifest_for_entry(entry) if entry else None
            m_ts = Path(mp).stat().st_mtime if (mp and Path(mp).exists()) else 0
            c_ts, _ = git_last_commit(pdir)
            last = max(float(info.get("started_ts") or 0), m_ts, float(c_ts))
            if now_ts - last < STALL_ALERT_SEC:
                continue
            stall_alerted.add(marker_id)
            mins = int((now_ts - last) / 60)
            title = format_project_title(f"Sesión sin avances: {impl}", Path(pdir).name, impl)
            body = (f"La sesión (pid {info.get('pid')}) sigue viva pero lleva {mins} min sin commits ni cambios "
                    "en el manifiesto. Puede estar en un fix grande o atascada; si sigue así, revísala en la compu.")
            try:
                client.send_message(target_chat, format_message("info", title, body))
            except Exception:
                pass
            print(f"[{now_iso()}] [DAEMON] Aviso de sesión sin avances: {key} ({mins} min).", flush=True)

    def ensure_pid_ownership():
        """Si otro daemon vivo es dueño de daemon.pid, este se retira; si falta, lo reescribe."""
        info = read_pid_file_raw(runtime_dir) or {}
        owner = _int_or(info.get("pid"), 0)
        if owner == my_pid:
            return True
        if owner and owner in local_daemon_pids(runtime_dir):
            print(f"[{now_iso()}] [DAEMON] El daemon pid={owner} es el dueño de este bot; este ({my_pid}) se retira.", flush=True)
            return False
        _atomic_write_json(pid_file, {"pid": my_pid, "started_at": now_iso(),
                                      "token_hash": token_fingerprint(token), "reclaimed": True})
        print(f"[{now_iso()}] [DAEMON] daemon.pid faltaba o era de un proceso muerto; reescrito (pid={my_pid}).", flush=True)
        return True

    def handle_conflict():
        """HTTP 409 persistente: elimina duplicados locales del mismo bot o avisa que otro equipo lo usa."""
        now_ts = time.time()
        dups = [p for p in local_daemon_pids(runtime_dir) if p != my_pid]
        if dups:
            for p in dups:
                try:
                    os.kill(p, signal.SIGKILL)  # SIGKILL: el duplicado no ejecuta su limpieza de daemon.pid
                except OSError:
                    pass
            print(f"[{now_iso()}] [DAEMON] HTTP 409: detenidos daemons duplicados del mismo bot: {dups}.", flush=True)
            conflict_state["since"] = 0.0
            return
        if now_ts - conflict_state["alerted"] >= CONFLICT_ALERT_EVERY_SEC:
            conflict_state["alerted"] = now_ts
            mins = int((now_ts - conflict_state["since"]) / 60)
            body = (f"Hace {mins} min que otro proceso consume este bot (HTTP 409) y no está en esta compu. "
                    "Mientras siga, los botones y respuestas pueden no llegar. Detén la escucha en el otro equipo "
                    "(telegram-bridge daemon stop) o usa otro bot.")
            try:
                client.send_message(target_chat, format_message("error", "Conflicto de escucha en Telegram", body))
            except Exception:
                pass
            print(f"[{now_iso()}] [WARN] HTTP 409 persistente sin duplicados locales; aviso enviado.", flush=True)

    last_watchdog = [0.0]

    def run_watchdog():
        if time.monotonic() - last_watchdog[0] < WATCHDOG_EVERY_SEC:
            return True
        last_watchdog[0] = time.monotonic()
        if not ensure_pid_ownership():
            return False
        try:
            review_ended_sessions()
            review_stalled_sessions()
        except Exception as e:
            print(f"[{now_iso()}] [WARN] Vigilante de sesiones: {e}", flush=True)
        return True

    def prune_finished_projects():
        """Retira proyectos ya terminados (released/canceled) y devuelve cuántos siguen activos."""
        with state_lock:
            # Un botón de redeploy pendiente no retiene un proyecto ya liberado/cancelado.
            busy_keys = {r.get("project_key") for r in active_requests.values()
                         if r.get("kind") not in PERSISTED_REQUEST_KINDS + (SUGGEST_KIND,)}
        removed = []
        with _FileLock(runtime_dir / "daemon.lock"):
            projects = load_projects_registry(runtime_dir)
            if not projects:
                return 0
            changed = False
            for k in list(projects.keys()):
                if k in busy_keys:
                    continue
                mp = manifest_for_entry(projects[k])
                if mp and mp.exists():
                    m = load_yaml_file(mp) or {}
                    st = m.get("status")
                    if st in ("released", "canceled") or m.get("control") == "local":
                        why = st if st in ("released", "canceled") else "control local"
                        print(f"[{now_iso()}] [DAEMON] Retirando proyecto de la escucha: {k} ({why})", flush=True)
                        del projects[k]
                        removed.append(k)
                        changed = True
            if changed:
                save_projects_registry(runtime_dir, projects)
            remaining = len(projects)
        if removed:
            with state_lock:
                stale = [r for r in active_requests.values() if r.get("kind") == REDEPLOY_ACTION and r.get("project_key") in removed]
                for r in stale:
                    active_requests.pop(r["req_id"], None)
            for r in stale:
                drop_redeploy_request(r["req_id"])
                try:
                    client.edit_message_text(
                        target_chat, r.get("msg_id"),
                        r.get("html_text", "") + "\n\n✅ <i>La implementación ya terminó (liberada o cancelada).</i>",
                        reply_markup={"inline_keyboard": []},
                    )
                except Exception:
                    pass
        return remaining

    try:
        offset = client.get_offset()
        while not stop_event.is_set():
            if args.idle_timeout > 0 and (time.monotonic() - last_activity[0]) >= args.idle_timeout:
                print(f"[{now_iso()}] [DAEMON] Cerrando por inactividad ({args.idle_timeout}s).", flush=True)
                break

            if not run_watchdog():
                break
            remaining_projects = prune_finished_projects()
            with state_lock:
                has_pending = any(r.get("kind") != SUGGEST_KIND for r in active_requests.values())
            if (remaining_projects == 0 and not has_pending and (time.monotonic() - last_activity[0]) > 5
                    and not active_sessions(runtime_dir) and not remote_create_enabled_anywhere()):
                print(f"[{now_iso()}] [DAEMON] Todas las implementaciones terminaron. Deteniendo escucha.", flush=True)
                break

            try:
                updates = client.call(
                    "getUpdates",
                    {
                        "offset": offset,
                        "timeout": 15,
                        "allowed_updates": ["message", "callback_query"],
                    },
                    http_timeout=30,
                )
            except RuntimeError as e:
                print(f"[{now_iso()}] [WARN] Error getUpdates: {e}", flush=True)
                if "409" in str(e):
                    if not conflict_state["since"]:
                        conflict_state["since"] = time.time()
                    elif time.time() - conflict_state["since"] >= CONFLICT_ACT_AFTER_SEC:
                        if not ensure_pid_ownership():
                            break
                        handle_conflict()
                time.sleep(3)
                continue
            conflict_state["since"] = 0.0

            for upd in updates or []:
                try:
                    offset = upd["update_id"] + 1
                    client.save_offset(offset)

                    cb = upd.get("callback_query")
                    if cb:
                        chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
                        if chat_id not in allowed_set:
                            client.answer_callback(cb["id"], "No autorizado.")
                            continue
                        data = cb.get("data", "")
                        req_id, _, choice_key = data.partition(":")
                        with state_lock:
                            req_meta = active_requests.pop(req_id, None)
                        if not req_meta:
                            client.answer_callback(cb["id"], "Esta solicitud ya fue respondida o expiró.")
                            continue
                        label = req_meta["options_map"].get(choice_key, choice_key)
                        sender = cb.get("from", {})
                        who = sender.get("username") or sender.get("first_name") or chat_id
                        last_activity[0] = time.monotonic()
                        complete_request(req_meta, {
                            "status": "answered",
                            "mode": "button",
                            "choice": choice_key,
                            "label": label,
                            "text": label,
                            "chat_id": chat_id,
                            "answered_by": who,
                            "answered_at": now_iso(),
                        })
                        client.answer_callback(cb["id"], f"Recibido: {label[:80]}")
                        continue

                    msg = upd.get("message")
                    if msg:
                        chat_id = str(msg.get("chat", {}).get("id", ""))
                        if chat_id not in allowed_set:
                            continue
                        text = (msg.get("text") or "").strip()
                        if not text:
                            continue
                        last_activity[0] = time.monotonic()
                        low = text.lower()
                        sender = msg.get("from", {})
                        who = str(sender.get("username") or sender.get("first_name") or chat_id)[:64]

                        # Comandos con argumentos: /cmd@MiBot args → cmd, args (texto nunca va a un shell).
                        cmd_name, cmd_rest = "", ""
                        if text.startswith("/"):
                            head, _, cmd_rest = text.partition(" ")
                            cmd_name = head[1:].split("@", 1)[0].lower()
                            cmd_rest = cmd_rest.strip()
                            if cmd_name in ("status", "stop", "stop_daemon"):
                                low = "/" + cmd_name

                        if cmd_name in ("help", "start", "ayuda"):
                            send_help(chat_id, cmd_rest.split()[0] if cmd_rest else "")
                            continue

                        if cmd_name in ("projects", "proyectos"):
                            for chunk in chunk_html_blocks([format_projects()]):
                                client.send_message(chat_id, chunk)
                            continue

                        if cmd_name in ("new", "run", "take"):
                            if len(text) > MAX_REMOTE_DESCRIPTION + 200:
                                client.send_message(chat_id, format_message("warn", f"/{cmd_name}", f"Mensaje demasiado largo (máx. {MAX_REMOTE_DESCRIPTION} caracteres de descripción)."))
                                continue
                            parts = cmd_rest.split(None, 2) if cmd_name == "new" else cmd_rest.split()
                            usage = {
                                "new": "/new <proyecto> <nombre-corto> <descripción…>",
                                "run": "/run <proyecto> <nombre>",
                                "take": "/take <proyecto> <nombre>",
                            }[cmd_name]
                            min_parts = 2
                            if len(parts) < min_parts or (cmd_name != "new" and len(parts) != 2):
                                client.send_message(chat_id, format_message("info", f"Uso de /{cmd_name}", usage))
                                continue
                            info, err = resolve_project_by_name(known_projects(force=True), parts[0])
                            if err:
                                client.send_message(chat_id, format_message("warn", f"/{cmd_name}", err))
                                continue
                            print(f"[{now_iso()}] [DAEMON] /{cmd_name} solicitado por {who}: {info['name']} · {parts[1][:60]}", flush=True)
                            if cmd_name == "new":
                                level, title, body = new_implementation(info, parts[1], parts[2] if len(parts) > 2 else "", who)
                            elif cmd_name == "run":
                                level, title, body = run_implementation(info, parts[1], who)
                            else:
                                level, title, body = take_implementation(info, parts[1], who)
                            client.send_message(chat_id, format_message(level, title, body))
                            continue

                        if low in ("/status", "status"):
                            client.send_message(chat_id, format_all_status())
                            continue

                        if low in ("/stop", "/stop_daemon"):
                            client.send_message(chat_id, format_message("info", "Escucha detenida", "El proceso compartido de Telegram se ha detenido."))
                            stop_event.set()
                            break

                        if low.startswith("/pause") or low in ("pause", "pausar"):
                            flt = text.split(None, 1)[1].strip().lower() if " " in text else ""
                            affected = []
                            with _FileLock(runtime_dir / "daemon.lock"):
                                projects = load_projects_registry(runtime_dir)
                                for k, ent in projects.items():
                                    if not flt or flt in ent.get("project_name", "").lower() or flt in ent.get("implementation", "").lower():
                                        ent["paused"] = True
                                        affected.append(f"{ent.get('project_name')} · {ent.get('implementation')}")
                                save_projects_registry(runtime_dir, projects)
                            detail = "\n".join(f"• {a}" for a in affected) if affected else "No coincidió ningún proyecto activo."
                            client.send_message(chat_id, format_message("warn", "Pausa aplicada", detail))
                            continue

                        if low.startswith("/resume"):
                            flt = text.split(None, 1)[1].strip().lower() if " " in text else ""
                            affected = []
                            with _FileLock(runtime_dir / "daemon.lock"):
                                projects = load_projects_registry(runtime_dir)
                                for k, ent in projects.items():
                                    if not flt or flt in ent.get("project_name", "").lower() or flt in ent.get("implementation", "").lower():
                                        ent["paused"] = False
                                        affected.append(f"{ent.get('project_name')} · {ent.get('implementation')}")
                                save_projects_registry(runtime_dir, projects)
                            detail = "\n".join(f"• {a}" for a in affected) if affected else "No coincidió ningún proyecto activo."
                            client.send_message(chat_id, format_message("success", "Pausa retirada", detail))
                            continue

                        # Confirmación explícita de release remoto: LIBERAR <impl>
                        if text.startswith("LIBERAR "):
                            target_impl = text[len("LIBERAR "):].strip()
                            matched_rel = None
                            for ent in load_projects_registry(runtime_dir).values():
                                if ent.get("implementation") == target_impl and ent.get("allow_remote_release"):
                                    matched_rel = ent
                                    break
                            if not matched_rel and IMPL_SLUG_RE.match(target_impl or ""):
                                # Explica por qué no se libera una implementación conocida pero no registrada.
                                reason = None
                                for info in known_projects(force=True):
                                    mp = manifest_path_for(info["project_dir"], info.get("output_path"), target_impl)
                                    if not mp.exists():
                                        continue
                                    m = load_yaml_file(mp) or {}
                                    in_reg = make_project_key(info["project_dir"], target_impl) in load_projects_registry(runtime_dir)
                                    if effective_control(m, in_reg) == "local":
                                        reason = (f"{info['name']} · {target_impl} está bajo control local; se libera desde la computadora "
                                                  f"o transfiérela con /take {info['name']} {target_impl}.")
                                    elif not info["remote"].get("allow_remote_release"):
                                        reason = f"{info['name']} · {target_impl}: el release remoto está desactivado (allow_remote_release: false)."
                                    else:
                                        reason = f"{info['name']} · {target_impl} no está registrada en la escucha; usa /run {info['name']} {target_impl}."
                                    break
                                if reason:
                                    client.send_message(chat_id, format_message("warn", "LIBERAR no aplicado", reason))
                                    continue
                            if matched_rel and entry_control(matched_rel) == "local":
                                client.send_message(chat_id, format_message(
                                    "warn", f"[{matched_rel['project_name']} · {target_impl}] Control local",
                                    "La implementación se administra desde la computadora; no se libera desde aquí. "
                                    f"Transfiérela con /take {matched_rel['project_name']} {target_impl} o libérala en la compu.",
                                ))
                                continue
                            if matched_rel:
                                client.send_message(
                                    chat_id,
                                    format_message("release", f"[{matched_rel['project_name']} · {target_impl}] Liberando", "Ejecutando cierre y release…"),
                                )
                                print(f"[{now_iso()}] [DAEMON] LIBERAR confirmado: {matched_rel['project_name']} · {target_impl}", flush=True)
                                launch_agent_for_project(matched_rel, mode="release")
                                continue

                        # Texto libre: enrutar por Reply exacto o única pregunta pendiente
                        reply_msg_id = (msg.get("reply_to_message") or {}).get("message_id")
                        with state_lock:
                            routed, reason = route_free_text_request(active_requests, reply_to_msg_id=reply_msg_id)
                            if reason in ("reply_match", "single_match") and routed:
                                active_requests.pop(routed["req_id"], None)

                        if reason == "ambiguous":
                            pend_list = "\n".join(
                                f"• [{r.get('project_name')} · {r.get('implementation')}] (fix {r.get('fix_hash') or 'general'})"
                                for r in routed
                            )
                            client.send_message(
                                chat_id,
                                format_message(
                                    "warn",
                                    f"Hay {len(routed)} decisiones pendientes",
                                    pend_list + "\n\nHaz Reply (responder) al mensaje exacto que quieres contestar o pulsa uno de sus botones.",
                                ),
                            )
                        elif reason in ("reply_match", "single_match") and routed:
                            sender = msg.get("from", {})
                            who = sender.get("username") or sender.get("first_name") or chat_id
                            matched_key = None
                            for k in routed["options_map"]:
                                if low == k.lower():
                                    matched_key = k
                                    break
                            complete_request(routed, {
                                "status": "answered",
                                "mode": "text",
                                "choice": matched_key or "custom",
                                "label": routed["options_map"].get(matched_key, text) if matched_key else text,
                                "text": text,
                                "chat_id": chat_id,
                                "answered_by": who,
                                "answered_at": now_iso(),
                            })
                            client.send_message(
                                chat_id,
                                f"👍 Recibido para <b>[{html.escape(routed.get('project_name', ''))} · {html.escape(routed.get('implementation', ''))}]</b>: "
                                f"<code>{html.escape(text[:200])}</code>",
                            )
                        else:
                            client.send_message(
                                chat_id,
                                format_message(
                                    "info",
                                    "Sin decisiones pendientes",
                                    "Comandos: /help (con sugerencias), /projects, /status, /new, /run, /take, /pause [proyecto], /resume [proyecto], /stop.",
                                ),
                            )
                except Exception as e:
                    # Un mensaje que falla (p. ej. red caída al responder /status) no debe tumbar el
                    # daemon compartido: se registra y se sigue con el siguiente (1.7.2).
                    print(
                        f"[{now_iso()}] [WARN] Error procesando update {upd.get('update_id')}: "
                        f"{redact(e, client.token)}",
                        flush=True,
                    )
    finally:
        stop_event.set()
        # Solo borra daemon.pid si es el suyo: un daemon viejo que termina no debe dejar sin
        # registro al vigente (el siguiente `daemon start` arrancaría un duplicado → HTTP 409).
        remove_own_pid_file(runtime_dir, my_pid)
        print(f"[{now_iso()}] [DAEMON] Finalizado.", flush=True)


def cmd_session(args):
    """Marcadores de sesión y canal de control desde los prompts (sesiones locales o lanzadas por el daemon).

    start  : marca una sesión LOCAL en curso (heartbeat; repetir en cada commit la renueva). Las
             sesiones lanzadas por el daemon (WORKFLOW_AGENTS_CHANNEL=telegram) ya tienen marcador.
    stop   : retira el marcador local.
    control: imprime el canal de control efectivo; con --set local|remote lo cambia y lo registra.
    """
    _load_env_from_config(args)
    token, _ = parse_credentials(args, require_chat_id=False)
    runtime_dir = resolve_runtime_dir(token, args.runtime_dir)
    project_dir = os.path.abspath(os.getcwd())
    impl = args.implementation
    if not IMPL_SLUG_RE.match(impl or ""):
        sys.exit("[ERROR] Nombre de implementación inválido.")
    key = make_project_key(project_dir, impl)
    launched_by = "telegram" if os.environ.get(CHANNEL_ENV, "").lower() == "telegram" else "local"
    out = {"implementation": impl, "launched_by": launched_by}
    if args.session_action == "start":
        if launched_by == "local":
            write_session_marker(runtime_dir, key, project_dir, impl, 0, "local", args.mode or "continue")
            register_known_project(runtime_dir, project_dir, args.config, args.output_path, token)
            out["status"] = "local_session_marked"
        else:
            out["status"] = "daemon_session"
    elif args.session_action == "stop":
        path = session_marker_path(runtime_dir, key)
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            info = {}
        if info.get("channel") == "local":
            path.unlink(missing_ok=True)
            out["status"] = "local_session_cleared"
        else:
            out["status"] = "nothing_to_clear"
    else:
        mp = manifest_path_for(project_dir, args.output_path, impl)
        if not mp.exists():
            sys.exit(f"[ERROR] No existe el manifiesto de {impl}.")
        manifest = load_yaml_file(mp) or {}
        in_reg = key in load_projects_registry(runtime_dir)
        current = effective_control(manifest, in_reg)
        out.update({"control": current, "explicit": manifest.get("control") in ("remote", "local"),
                    "in_daemon_registry": in_reg,
                    "sessions": [{k: v for k, v in x.items() if k in ("implementation", "channel", "mode", "started_at")}
                                 for x in active_sessions(runtime_dir, project_dir=project_dir)]})
        if args.set and args.set != current or (args.set and not out["explicit"]):
            by = f"{launched_by}:{getpass.getuser()}" if launched_by == "local" else "telegram:daemon"
            set_manifest_control(mp, args.set, by, args.reason or "")
            out["control"] = args.set
            out["changed"] = True
    print(json.dumps(out, ensure_ascii=False))


# ── Configuración guiada (/config-telegram y CLI) ──────────────────────────

def write_env_file_secure(env_path, updates):
    """Actualiza o crea un archivo .env con permisos 0o600 preservando otras variables."""
    p = Path(env_path)
    lines = []
    seen = set()
    if p.exists():
        for raw in p.read_text(encoding="utf-8").splitlines():
            stripped = raw.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k = stripped.split("=", 1)[0].strip()
                if k in updates:
                    lines.append(f"{k}={updates[k]}")
                    seen.add(k)
                    continue
            lines.append(raw)
    for k, v in updates.items():
        if k not in seen:
            lines.append(f"{k}={v}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def ensure_gitignore_entries(gitignore_path, entries):
    p = Path(gitignore_path)
    existing = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    existing_set = {ln.strip() for ln in existing}
    to_add = [e for e in entries if e not in existing_set]
    if not to_add:
        return []
    new_lines = list(existing)
    if new_lines and new_lines[-1].strip():
        new_lines.append("")
    new_lines.append("# Telegram remote bridge (secretos y estado local)")
    new_lines.extend(to_add)
    p.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return to_add


def update_fixes_config_remote(config_path, remote_values):
    """Inserta o actualiza implementations.remote en fixes-config.yaml."""
    p = Path(config_path)
    if _pyyaml is not None:
        data = _pyyaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
        if not isinstance(data, dict):
            data = {}
        impl = data.get("implementations")
        if not isinstance(impl, dict):
            impl = {}
            data["implementations"] = impl
        existing_remote = impl.get("remote") if isinstance(impl.get("remote"), dict) else {}
        impl["remote"] = {**existing_remote, **remote_values}
        p.write_text(_pyyaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return True

    # Fallback sin PyYAML
    notify_yaml = "\n".join(f'      - "{ev}"' for ev in remote_values["notify_on"])
    agent_cmd_val = f'"{remote_values["agent_command"]}"' if remote_values.get("agent_command") else "null"
    block = (
        "  remote:\n"
        f'    enabled: {"true" if remote_values["enabled"] else "false"}\n'
        f'    provider: "telegram"\n'
        f'    env_file: "{remote_values["env_file"]}"\n'
        f'    env_prefix: "{remote_values["env_prefix"]}"\n'
        f'    script: "{remote_values["script"]}"\n'
        f'    auto_start_daemon: {"true" if remote_values["auto_start_daemon"] else "false"}\n'
        f'    prevent_sleep: {"true" if remote_values["prevent_sleep"] else "false"}\n'
        f'    ask_timeout_sec: {remote_values["ask_timeout_sec"]}\n'
        f'    include_github_url: {"true" if remote_values["include_github_url"] else "false"}\n'
        f'    notify_on:\n{notify_yaml}\n'
        f'    allow_remote_release: {"true" if remote_values["allow_remote_release"] else "false"}\n'
        f'    max_remote_sessions: {remote_values["max_remote_sessions"]}\n'
        f'    max_redeploy_attempts: {remote_values.get("max_redeploy_attempts", DEFAULT_MAX_REDEPLOY_ATTEMPTS)}\n'
        f'    agent_command: {agent_cmd_val}\n'
        f'    allow_remote_create: {"true" if remote_values.get("allow_remote_create") else "false"}\n'
        f'    generate_command: {json.dumps(remote_values["generate_command"]) if remote_values.get("generate_command") else "null"}\n'
    )
    if not p.exists():
        p.write_text("implementations:\n" + block, encoding="utf-8")
        return True
    raw = p.read_text(encoding="utf-8")
    if "\nimplementations:" not in "\n" + raw:
        p.write_text(raw.rstrip("\n") + "\n\nimplementations:\n" + block, encoding="utf-8")
    else:
        # Reemplazar bloque remote existente si existe, o anexar al final
        if re.search(r"(?m)^  remote:\s*$", raw):
            raw = re.sub(r"(?ms)^  remote:\n(?:    .*\n?)*", block, raw)
            p.write_text(raw, encoding="utf-8")
        else:
            p.write_text(raw.rstrip("\n") + "\n" + block, encoding="utf-8")
    return True


def _str_to_bool(val):
    return str(val).strip().lower() in ("1", "true", "yes", "si", "sí", "s")


def cmd_configure(args):
    """Configura de forma segura .env.telegram, .gitignore y fixes-config.yaml."""
    env_path = Path(args.env_file or ".env.telegram")
    prefix = args.env_prefix or "TELEGRAM_"

    # 1. Resolver token (CLI, stdin, archivo existente o prompt seguro getpass)
    token = (args.bot_token or "").strip()
    if not token and args.bot_token_stdin:
        token = sys.stdin.readline().strip()
    if not token and env_path.exists():
        load_env_file(env_path)
        token = os.environ.get(f"{prefix}BOT_TOKEN", "").strip()
    if not token:
        token = os.environ.get(f"{prefix}BOT_TOKEN", "").strip()
    if not token and sys.stdin.isatty():
        token = getpass.getpass("Pega tu TELEGRAM_BOT_TOKEN (de @BotFather, entrada oculta): ").strip()
    if not token:
        sys.exit("[ERROR] Se requiere TELEGRAM_BOT_TOKEN (--bot-token, --bot-token-stdin o ya presente en .env.telegram).")

    # 2. Resolver chat_id (CLI, archivo existente o descubrimiento automático con getUpdates)
    chat_id = (args.chat_id or "").strip()
    if not chat_id and env_path.exists():
        load_env_file(env_path)
        chat_id = (os.environ.get(f"{prefix}CHAT_ID", "") or os.environ.get(f"{prefix}ALLOWED_CHAT_IDS", "")).strip()

    bot_username = ""
    if not args.skip_telegram_check:
        client = TelegramClient(token, state_file=args.state_file)
        me = client.call("getMe")
        bot_username = me.get("username", "")
        if not chat_id and args.discover:
            print(
                f"[INFO] Bot conectado (@{bot_username}). Envía /start a @{bot_username} en Telegram "
                f"(esperando {args.discover_timeout}s)...",
                file=sys.stderr,
            )
            offset = client.get_offset()
            deadline = time.monotonic() + args.discover_timeout
            while time.monotonic() < deadline and not chat_id:
                wait = min(20, max(1, int(deadline - time.monotonic())))
                updates = client.call("getUpdates", {"offset": offset, "timeout": wait}, http_timeout=wait + 15)
                for upd in updates or []:
                    offset = upd["update_id"] + 1
                    client.save_offset(offset)
                    c = (upd.get("message") or {}).get("chat") or {}
                    if c.get("id"):
                        chat_id = str(c["id"])
                        break
    if not chat_id:
        sys.exit("[ERROR] No se obtuvo TELEGRAM_CHAT_ID. Pasa --chat-id <id> o usa --discover enviando /start al bot.")

    # 3. Guardar .env.telegram con permisos 0o600
    write_env_file_secure(env_path, {
        f"{prefix}BOT_TOKEN": token,
        f"{prefix}CHAT_ID": chat_id,
    })

    # 4. Asegurar .gitignore
    added_ignores = ensure_gitignore_entries(
        ".gitignore",
        [str(env_path), ".ia/.telegram-runtime/", ".ia/.telegram-offset*"],
    )

    # 5. Actualizar fixes-config.yaml
    script_path = args.script
    if not script_path:
        if Path(".ia/shared/fixes/scripts/telegram-bridge").exists():
            script_path = ".ia/shared/fixes/scripts/telegram-bridge"
        else:
            script_path = str(Path(__file__).resolve().parent / "telegram-bridge")

    notify_on = [x.strip() for x in (args.notify_on or "budget,decision,blocked,ready_to_release").split(",") if x.strip()]
    remote_values = {
        "enabled": True,
        "provider": "telegram",
        "env_file": str(env_path),
        "env_prefix": prefix,
        "script": script_path,
        "auto_start_daemon": _str_to_bool(args.auto_start_daemon),
        "prevent_sleep": _str_to_bool(args.prevent_sleep),
        "ask_timeout_sec": int(args.ask_timeout),
        "include_github_url": True,
        "notify_on": notify_on,
        "allow_remote_release": _str_to_bool(args.allow_remote_release),
        "max_remote_sessions": int(args.max_sessions),
        "max_redeploy_attempts": int(args.max_redeploy_attempts),
        "agent_command": absolutize_agent_command(args.agent_command) if args.agent_command else None,
        "allow_remote_create": _str_to_bool(args.allow_remote_create),
        "generate_command": absolutize_agent_command(args.generate_command) if args.generate_command else None,
    }
    update_fixes_config_remote(args.config, remote_values)

    # 5.1 Proyecto conocido por el daemon de este bot (para /projects, /new y /run).
    try:
        register_known_project(resolve_runtime_dir(token, args.runtime_dir), os.getcwd(), args.config, ".ia/results", token)
    except Exception as e:
        print(f"[WARN] No se pudo registrar el proyecto en el daemon: {e}", file=sys.stderr)
    if not args.skip_telegram_check:
        TelegramClient(token, state_file=args.state_file).set_my_commands(BOT_COMMANDS)

    # 6. Prueba de envío opcional
    test_sent = False
    if args.send_test and not args.skip_telegram_check:
        client = TelegramClient(token, state_file=args.state_file)
        client.send_message(
            chat_id,
            format_message(
                "success",
                "Telegram configurado correctamente",
                f"Proyecto: {Path.cwd().name}\n"
                f"Auto-escucha al correr implementaciones: {'Sí' if remote_values['auto_start_daemon'] else 'No'}\n"
                f"Relanzar sesiones CLI: {remote_values['agent_command'] or 'Manual (solo alertas/decisiones)'}\n"
                f"Release remoto: {'Habilitado (requiere texto LIBERAR)' if remote_values['allow_remote_release'] else 'Desactivado (solo desde tu compu)'}\n"
                f"Corregir y relanzar despliegue fallido: {'Botón [🛠 Corregir y relanzar], máx. ' + str(remote_values['max_redeploy_attempts']) + ' intentos' if remote_values['allow_remote_release'] else 'Solo desde tu compu (/apply-implementation <nombre> redeploy)'}\n"
                f"Crear implementaciones desde Telegram (/new): {'Habilitado' if remote_values['allow_remote_create'] else 'Desactivado'}\n"
                "Escribe /help para ver comandos y sugerencias.",
            ),
        )
        test_sent = True

    print(json.dumps({
        "status": "configured",
        "bot_username": bot_username or None,
        "chat_id": chat_id,
        "env_file": str(env_path),
        "config_file": args.config,
        "gitignore_added": added_ignores,
        "test_message_sent": test_sent,
        "remote": remote_values,
    }, ensure_ascii=False, indent=2))


def add_common_env_args(p):
    p.add_argument("--env-file", default="", help="Archivo .env con credenciales Telegram (opcional).")
    p.add_argument("--env-prefix", default="TELEGRAM_", help="Prefijo de variables (default TELEGRAM_).")
    p.add_argument("--state-file", default="", help="Archivo para offset de updates (default: dentro del daemon compartido).")
    p.add_argument("--runtime-dir", default="", help="Directorio runtime del daemon (default: compartido por token en ~/.workflow-agents/telegram-daemons/<hash>).")


def main():
    parser = argparse.ArgumentParser(
        description="Puente remoto vía Telegram Bot para implementaciones de workflow-agents."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # setup
    p_setup = sub.add_parser("setup", help="Valida el bot y detecta tu chat_id autorizado.")
    add_common_env_args(p_setup)
    p_setup.add_argument("--discover", action="store_true", help="Fuerza detección de chat_id escuchando un mensaje.")
    p_setup.add_argument("--send-test", action="store_true", help="Envía un mensaje de prueba si CHAT_ID ya existe.")
    p_setup.add_argument("--timeout", type=int, default=60, help="Segundos de espera al descubrir chat_id.")
    p_setup.set_defaults(func=cmd_setup)

    # configure
    p_cfg = sub.add_parser("configure", help="Configura .env.telegram, .gitignore y fixes-config.yaml.")
    add_common_env_args(p_cfg)
    p_cfg.add_argument("--bot-token", default="", help="Token del bot de @BotFather (evitar en historial; preferir --bot-token-stdin o .env.telegram).")
    p_cfg.add_argument("--bot-token-stdin", action="store_true", help="Lee el token desde stdin.")
    p_cfg.add_argument("--chat-id", default="", help="Tu chat_id autorizado (si se omite, usar --discover).")
    p_cfg.add_argument("--discover", action="store_true", help="Escucha un mensaje /start al bot para detectar tu chat_id.")
    p_cfg.add_argument("--discover-timeout", type=int, default=90, help="Segundos de espera para --discover.")
    p_cfg.add_argument("--config", default="fixes-config.yaml", help="Ruta a fixes-config.yaml.")
    p_cfg.add_argument("--script", default="", help="Ruta al script telegram-bridge para guardar en fixes-config.yaml.")
    p_cfg.add_argument("--agent-command", default="", help='Comando CLI para relanzar sesiones, ej. \'claude -p "/apply-implementation {name}"\'.')
    p_cfg.add_argument("--max-sessions", type=int, default=3, help="Tope de sesiones remotas consecutivas.")
    p_cfg.add_argument("--max-redeploy-attempts", type=int, default=DEFAULT_MAX_REDEPLOY_ATTEMPTS, help="Tope de intentos remotos de corregir y relanzar un despliegue fallido (default 2).")
    p_cfg.add_argument("--ask-timeout", type=int, default=300, help="Segundos de espera síncrona antes de delegar al daemon.")
    p_cfg.add_argument("--notify-on", default="budget,decision,blocked,ready_to_release", help="Eventos separados por coma.")
    p_cfg.add_argument("--allow-remote-release", default="false", help="true|false (default false).")
    p_cfg.add_argument("--allow-remote-create", default="false", help="true|false (default false): permite /new <proyecto> <nombre> <descripción> desde Telegram.")
    p_cfg.add_argument("--generate-command", default="", help='Plantilla para /new; default derivada de --agent-command: \'claude -p "/generate-implementation {name} remote-request:{request_file}"\'.')
    p_cfg.add_argument("--auto-start-daemon", default="true", help="true|false (default true).")
    p_cfg.add_argument("--prevent-sleep", default="true", help="true|false (default true; usa caffeinate en macOS).")
    p_cfg.add_argument("--send-test", action="store_true", help="Envía mensaje de prueba al terminar.")
    p_cfg.add_argument("--skip-telegram-check", action="store_true", help="Omite llamada de red a Telegram (para pruebas/offline).")
    p_cfg.set_defaults(func=cmd_configure)

    # notify
    p_notify = sub.add_parser("notify", help="Envía una notificación unidireccional a Telegram.")
    add_common_env_args(p_notify)
    p_notify.add_argument("--level", choices=list(LEVEL_ICONS.keys()), default="info")
    p_notify.add_argument("--title", required=True, help="Título del aviso.")
    p_notify.add_argument("--body", default="", help="Cuerpo del mensaje (sin secretos).")
    p_notify.add_argument("--footer", default="", help="Nota final en cursiva.")
    p_notify.add_argument("--url", default="", help="URL opcional para botón de enlace (ej. rama/PR en GitHub).")
    p_notify.add_argument("--url-label", default="Ver en GitHub", help="Texto del botón de enlace.")
    p_notify.add_argument("--include-github-url", action="store_true", help="Detecta automáticamente la URL de la rama en GitHub.")
    p_notify.add_argument("--implementation", default="", help="Nombre de la implementación (permite botones de sesión vía daemon).")
    p_notify.add_argument("--output-path", default=".ia/results", help="Ruta base de resultados.")
    p_notify.add_argument("--action", choices=["", REDEPLOY_ACTION, START_IMPL_ACTION], default="", help="Botones de acción vía daemon: 'redeploy' adjunta [🛠 Corregir y relanzar] / [⏸ Lo reviso en la compu] (despliegue fallido); 'start_impl' adjunta [▶ Iniciar implementación] / [⏸ Dejar planificada] (plan listo de /generate-implementation remoto). Requieren --implementation.")
    p_notify.add_argument("--dry-run", action="store_true", help="Construye el mensaje sin enviarlo.")
    p_notify.set_defaults(func=cmd_notify)

    # ask
    p_ask = sub.add_parser("ask", help="Envía una pregunta con botones y espera la decisión del desarrollador.")
    add_common_env_args(p_ask)
    p_ask.add_argument("--level", choices=list(LEVEL_ICONS.keys()), default="decision")
    p_ask.add_argument("--title", required=True, help="Título de la decisión.")
    p_ask.add_argument("--question", required=True, help="Contexto y pregunta concreta.")
    p_ask.add_argument("--option", action="append", default=[], help="Opción en formato 'clave:Etiqueta' (repetible).")
    p_ask.add_argument("--footer", default="", help="Instrucción final.")
    p_ask.add_argument("--url", default="", help="URL opcional (ej. commit/rama en GitHub).")
    p_ask.add_argument("--url-label", default="Ver en GitHub")
    p_ask.add_argument("--include-github-url", action="store_true")
    p_ask.add_argument("--implementation", default="", help="Nombre de la implementación (para retomar vía daemon tras timeout).")
    p_ask.add_argument("--output-path", default=".ia/results", help="Ruta base de resultados.")
    p_ask.add_argument("--fix-hash", default="", help="Hash del fix bloqueado (opcional).")
    p_ask.add_argument("--timeout", type=int, default=300, help="Segundos máximos de espera (0 = sin límite).")
    p_ask.add_argument("--dry-run", action="store_true", help="Muestra payload sin enviarlo.")
    p_ask.set_defaults(func=cmd_ask)

    # daemon
    p_daemon = sub.add_parser("daemon", help="Gestiona el proceso de escucha automático en segundo plano.")
    add_common_env_args(p_daemon)
    p_daemon.add_argument("daemon_action", choices=["start", "status", "stop"], help="Acción del proceso en segundo plano.")
    p_daemon.add_argument("implementation", nargs="?", default="", help="Nombre corto de la implementación.")
    p_daemon.add_argument("--config", default="fixes-config.yaml", help="Ruta a fixes-config.yaml.")
    p_daemon.add_argument("--output-path", default=".ia/results", help="Ruta base de resultados.")
    p_daemon.add_argument("--idle-timeout", type=int, default=86400, help="Segundos de inactividad antes de auto-cerrarse (default 24h).")
    p_daemon.add_argument("--no-caffeinate", action="store_true", help="No envolver con caffeinate en macOS.")
    p_daemon.add_argument("--dry-run", action="store_true")
    p_daemon.set_defaults(func=cmd_daemon)

    # session (marcadores de sesión local y canal de control)
    p_sess = sub.add_parser("session", help="Marca sesiones locales y consulta/cambia el canal de control (control: remote|local).")
    add_common_env_args(p_sess)
    p_sess.add_argument("session_action", choices=["start", "stop", "control"])
    p_sess.add_argument("implementation", help="Nombre corto de la implementación.")
    p_sess.add_argument("--mode", default="continue", help="Modo de la sesión (informativo).")
    p_sess.add_argument("--set", choices=["local", "remote"], default="", help="Con 'control': cambia el canal y lo registra en el manifiesto.")
    p_sess.add_argument("--reason", default="", help="Motivo del cambio de control (se registra en el log).")
    p_sess.add_argument("--config", default="fixes-config.yaml", help="Ruta a fixes-config.yaml.")
    p_sess.add_argument("--output-path", default=".ia/results", help="Ruta base de resultados.")
    p_sess.set_defaults(func=cmd_session)

    # _daemon-run (interno, invocado por daemon start)
    p_drun = sub.add_parser("_daemon-run", help=argparse.SUPPRESS)
    add_common_env_args(p_drun)
    p_drun.add_argument("--implementation", default="")
    p_drun.add_argument("--config", default="fixes-config.yaml")
    p_drun.add_argument("--output-path", default=".ia/results")
    p_drun.add_argument("--idle-timeout", type=int, default=86400)
    p_drun.set_defaults(func=cmd_daemon_run)

    # watch
    p_watch = sub.add_parser("watch", help="Orquestador local para sesiones desatendidas de /apply-implementation.")
    add_common_env_args(p_watch)
    p_watch.add_argument("implementation_name", help="Nombre corto de la implementación.")
    p_watch.add_argument("--config", default="fixes-config.yaml", help="Ruta a fixes-config.yaml.")
    p_watch.add_argument("--output-path", default=".ia/results", help="Ruta base de resultados.")
    p_watch.add_argument("--agent-cmd", default="", help='Plantilla de comando CLI, ej. \'claude -p "/apply-implementation {name}"\'.')
    p_watch.add_argument("--max-sessions", type=int, default=None, help="Tope de sesiones remotas consecutivas.")
    p_watch.add_argument("--decision-timeout", type=int, default=14400, help="Segundos de espera por decisión (default 4h; 0 = infinito).")
    p_watch.add_argument("--dry-run", action="store_true", help="Valida configuración y manifiesto sin ejecutar.")
    p_watch.set_defaults(func=cmd_watch)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
