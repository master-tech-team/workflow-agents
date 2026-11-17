#!/usr/bin/env python3
"""Envía por correo (SMTP) el reporte de casos de uso de una implementación liberada.

Solo usa la librería estándar. Las credenciales SMTP se leen de variables de entorno
con un prefijo configurable (<PREFIX>HOST, <PREFIX>PORT, <PREFIX>USER, <PREFIX>PASS),
opcionalmente cargadas desde un archivo .env (KEY=VALUE). Nunca imprime secretos.

Ejemplo:
    send-release-report --report .ia/results/implementations/x/casos-uso-testers.md \
        --to qa@empresa.com --from noreply@empresa.com --from-name "Releases" \
        --subject "[Release] x — casos de uso a revisar" \
        --env-file supabase/.env.email --smtp-prefix AWS_SES_SMTP_
"""
import argparse
import html
import os
import re
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path


def load_env_file(path):
    """Carga KEY=VALUE de un archivo .env sin sobrescribir variables ya definidas."""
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


def inline_md(text):
    """Convierte el markdown en línea (código, negritas, cursivas, enlaces) a HTML."""
    out = []
    for i, part in enumerate(re.split(r"(`[^`]+`)", text)):
        if i % 2 == 1:
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
            continue
        part = html.escape(part)
        part = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", part)
        part = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", part)
        part = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', part)
        part = part.replace("&lt;br&gt;", "<br>")
        out.append(part)
    return "".join(out)


def split_row(line):
    cells = line.strip().strip("|").split("|")
    return [c.strip() for c in cells]


def md_to_html(md):
    """Markdown básico (títulos, listas, tablas, citas, código, párrafos) a HTML para correo."""
    lines = md.splitlines()
    body = []
    i = 0
    td = 'style="border:1px solid #d0d7de;padding:6px 8px;vertical-align:top;text-align:left"'
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            body.append('<pre style="background:#f6f8fa;padding:10px;border-radius:6px;overflow:auto">'
                        f"{html.escape(chr(10).join(block))}</pre>")
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            level = len(m.group(1))
            body.append(f"<h{level}>{inline_md(m.group(2))}</h{level}>")
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|?\s*:?-{3,}", lines[i + 1].strip()):
            header = split_row(stripped)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            t = ['<table style="border-collapse:collapse;font-size:13px;margin:8px 0">', "<tr>"]
            t += [f'<th {td} bgcolor="#f6f8fa">{inline_md(c)}</th>' for c in header]
            t.append("</tr>")
            for r in rows:
                t.append("<tr>" + "".join(f"<td {td}>{inline_md(c)}</td>" for c in r) + "</tr>")
            t.append("</table>")
            body.append("".join(t))
            continue
        if stripped.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            body.append('<blockquote style="border-left:4px solid #d0d7de;margin:8px 0;padding:4px 12px;color:#57606a">'
                        f"{inline_md(' '.join(quote))}</blockquote>")
            continue
        if re.match(r"^([-*]|\d+\.)\s+", stripped):
            ordered = bool(re.match(r"^\d+\.", stripped))
            tag = "ol" if ordered else "ul"
            items = []
            while i < len(lines) and re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                items.append(re.sub(r"^\s*([-*]|\d+\.)\s+", "", lines[i]))
                i += 1
            body.append(f"<{tag}>" + "".join(f"<li>{inline_md(x)}</li>" for x in items) + f"</{tag}>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|\||>|```|[-*]\s|\d+\.\s)", lines[i].strip()):
            para.append(lines[i].strip())
            i += 1
        if not para:
            para.append(stripped)
            i += 1
        body.append(f"<p>{inline_md(' '.join(para))}</p>")
    return ('<!doctype html><html><body style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
            'font-size:14px;color:#1f2328;line-height:1.5;max-width:1100px">'
            + "\n".join(body) + "</body></html>")


def main():
    parser = argparse.ArgumentParser(description="Envía por correo el reporte de casos de uso de una implementación.")
    parser.add_argument("--report", required=True, help="Ruta al markdown con los casos de uso.")
    parser.add_argument("--to", required=True, action="append", help="Destinatario (repetible o separado por comas).")
    parser.add_argument("--cc", action="append", default=[], help="Copia (repetible o separado por comas).")
    parser.add_argument("--from", dest="sender", required=True, help="Remitente (dominio verificado en el proveedor SMTP).")
    parser.add_argument("--from-name", default="", help="Nombre visible del remitente.")
    parser.add_argument("--reply-to", default="", help="Dirección de respuesta.")
    parser.add_argument("--subject", required=True, help="Asunto del correo.")
    parser.add_argument("--env-file", default="", help="Archivo .env con las credenciales SMTP (opcional).")
    parser.add_argument("--smtp-prefix", default="SMTP_", help="Prefijo de las variables SMTP (default SMTP_).")
    parser.add_argument("--no-attach", action="store_true", help="No adjuntar el markdown.")
    parser.add_argument("--dry-run", action="store_true", help="Construye el correo y valida credenciales sin enviarlo.")
    args = parser.parse_args()

    report = Path(args.report)
    if not report.exists():
        sys.exit(f"[ERROR] No existe el reporte: {report}")
    if args.env_file:
        load_env_file(args.env_file)

    prefix = args.smtp_prefix
    host = os.environ.get(f"{prefix}HOST", "")
    port = int(os.environ.get(f"{prefix}PORT", "587") or "587")
    user = os.environ.get(f"{prefix}USER", "")
    password = os.environ.get(f"{prefix}PASS", "") or os.environ.get(f"{prefix}PASSWORD", "")
    missing = [n for n, v in (("HOST", host), ("USER", user), ("PASS", password)) if not v]
    if missing:
        sys.exit(f"[ERROR] Faltan variables SMTP: {', '.join(prefix + m for m in missing)}")

    def expand(values):
        return [a.strip() for v in values for a in v.split(",") if a.strip()]

    to = expand(args.to)
    cc = expand(args.cc)
    md = report.read_text(encoding="utf-8")

    msg = EmailMessage()
    msg["Subject"] = args.subject
    msg["From"] = formataddr((args.from_name, args.sender)) if args.from_name else args.sender
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    if args.reply_to:
        msg["Reply-To"] = args.reply_to
    msg["Message-ID"] = make_msgid(domain=args.sender.split("@")[-1])
    msg.set_content(md)
    msg.add_alternative(md_to_html(md), subtype="html")
    if not args.no_attach:
        msg.add_attachment(md.encode("utf-8"), maintype="text", subtype="markdown", filename=report.name)

    recipients = to + cc
    if args.dry_run:
        print(f"[DRY-RUN] Correo listo: '{args.subject}' → {', '.join(recipients)} vía {host}:{port} "
              f"({len(md)} caracteres{', con adjunto' if not args.no_attach else ''}). No se envió.")
        return

    context = ssl.create_default_context()
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as s:
                s.login(user, password)
                s.send_message(msg, from_addr=args.sender, to_addrs=recipients)
        else:
            with smtplib.SMTP(host, port, timeout=30) as s:
                s.starttls(context=context)
                s.login(user, password)
                s.send_message(msg, from_addr=args.sender, to_addrs=recipients)
    except (smtplib.SMTPException, OSError) as e:
        sys.exit(f"[ERROR] No se pudo enviar el correo: {e}")
    print(f"[OK] Correo enviado: '{args.subject}' → {', '.join(recipients)} (Message-ID {msg['Message-ID']}).")


if __name__ == "__main__":
    main()
