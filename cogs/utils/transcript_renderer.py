import re
import html
import datetime as dt
from typing import Any, Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class TranscriptRenderer:
    _HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}){1,2}$")

    def esc(self, s: str) -> str:
        return html.escape(s, quote=False)

    def emoji_html(self, s: str) -> str:
        def repl(m: re.Match) -> str:
            animated, name, emoji_id = m.group(1), m.group(2), m.group(3)
            ext = "gif" if animated else "png"
            return f'<img class="emoji" alt="{name}" title="{name}" src="https://cdn.discordapp.com/emojis/{emoji_id}.{ext}" />'
        return re.sub(r"&lt;(a)?:([\w_]+):(\d+)&gt;", repl, s)

    def safe_hex(self, val: Optional[str]) -> Optional[str]:
        if not val:
            return None
        val = val.strip()
        return val if self._HEX_RE.match(val) else None

    def render_header(self, thread_name: str, ticket_number: Any, ticket_type: str) -> str:
        # New, Tailwind/shadcn-inspired style + badge CSS
        return f"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="utf-8">
          <meta name="viewport" content="width=device-width, initial-scale=1" />
          <title>Ticket #{ticket_number} - {self.esc(thread_name)}</title>
          <style>
            :root {{
              --bg:#0b0d13; --surface:#11141c; --surface-2:#141823; --surface-3:#0f1320;
              --border:#252a36; --border-2:#2e3545; --muted:#9aa3b2;
              --text:#e6e9ef; --text-soft:#c9ced7; --primary:#7c3aed; --primary-2:#a78bfa;
              --success:#10b981; --warning:#f59e0b; --danger:#ef4444; --accent:#3b82f6; --ring:rgba(124,58,237,.25);
              --radius:12px; --shadow-1:0 1px 0 rgba(0,0,0,.5),0 8px 24px rgba(0,0,0,.35);
              --shadow-2:0 10px 30px rgba(0,0,0,.45),0 1px inset rgba(255,255,255,.02);
              --mono:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,"Liberation Mono","Courier New",monospace;
              --sans:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,Inter,"Helvetica Neue",Arial,"Noto Sans","Apple Color Emoji","Segoe UI Emoji";
            }}
            html,body{{margin:0;padding:0;background:linear-gradient(180deg,var(--bg) 0%,#0a0c12 100%);color:var(--text);font-family:var(--sans);-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}}
            a{{color:var(--primary-2);text-decoration:none}} a:hover{{text-decoration:underline}}
            .container{{max-width:1080px;margin:0 auto}}
            .header{{position:sticky;top:0;z-index:10;backdrop-filter:blur(8px);background:linear-gradient(180deg,rgba(17,20,28,.85) 0%,rgba(17,20,28,.65) 100%);border-bottom:1px solid var(--border)}}
            .header-inner{{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:18px 20px}}
            .title{{margin:0;font-size:16px;letter-spacing:.02em;color:var(--text-soft)}}
            .title strong{{color:var(--text);font-size:18px}}
            .badges{{display:flex;align-items:center;gap:8px}}
            .badge{{display:inline-flex;align-items:center;gap:8px;padding:6px 10px;border:1px solid var(--border);border-radius:999px;background:linear-gradient(180deg,var(--surface-2),var(--surface));color:var(--text-soft);font-size:12px}}
            .badge-dot{{width:6px;height:6px;border-radius:999px;background:var(--accent)}}
            .badge--type .badge-dot{{background:var(--primary)}}
            .badge--status.closed .badge-dot{{background:var(--danger)}}
            .badge--status.open .badge-dot{{background:var(--success)}}
            .wrap{{padding:24px 16px 40px}}
            .message{{display:grid;grid-template-columns:48px 1fr;gap:14px;padding:14px;margin:12px 0;background:linear-gradient(180deg,var(--surface-3),var(--surface));border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--shadow-1);transition:border-color .2s ease,transform .2s ease,background .2s ease}}
            .message:hover{{border-color:var(--border-2);transform:translateY(-1px)}}
            .message-avatar .avatar{{width:44px;height:44px;border-radius:50%;border:1px solid var(--border);box-shadow:var(--shadow-2);background:#0b0d13;object-fit:cover}}
            .message-content{{min-width:0;display:flex;flex-direction:column;gap:8px}}
            .message-header{{display:flex;align-items:baseline;gap:10px}}
            .username{{font-weight:600;color:var(--text)}}
            .timestamp{{font-size:12px;color:var(--muted)}}
            .reply{{display:grid;grid-template-columns:6px 1fr;gap:10px;border-radius:10px;background:linear-gradient(180deg,rgba(59,130,246,.06),rgba(59,130,246,.03));border:1px solid rgba(59,130,246,.12);padding:8px 10px}}
            .reply-bar{{width:6px;border-radius:999px;background:linear-gradient(180deg,var(--accent),var(--primary));opacity:.9}}
            .reply-inner{{display:flex;flex-direction:column;gap:4px}}
            .reply-author{{font-weight:600;color:var(--text-soft);font-size:13px}}
            .reply-text{{color:var(--muted);font-size:13px}}
            .message-body-text{{color:var(--text);line-height:1.55;word-wrap:break-word;white-space:pre-wrap}}
            .message-attachment{{margin-top:6px}}
            .attachment-image{{width:100%;max-width:520px;border-radius:10px;border:1px solid var(--border);background:#0a0c12}}
            .attachment-link{{color:var(--primary-2);font-family:var(--mono);font-size:13px;padding:8px 10px;border-radius:8px;border:1px dashed var(--border);background:linear-gradient(180deg,var(--surface-2),var(--surface));display:inline-flex}}
            .embed-container{{margin-top:4px;padding:10px;border-radius:12px;background:linear-gradient(180deg,rgba(255,255,255,.02),rgba(255,255,255,.01));border:1px solid var(--border);box-shadow:var(--shadow-1);position:relative}}
            .embed-container::before{{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;border-radius:12px 0 0 12px;background:linear-gradient(180deg,var(--primary),var(--accent));opacity:.9}}
            .embed-author{{display:flex;align-items:center;gap:8px;margin-bottom:6px;color:var(--text-soft);font-size:13px}}
            .embed-author-icon{{width:18px;height:18px;border-radius:50%;border:1px solid var(--border);object-fit:cover}}
            .embed-author-name{{color:var(--text-soft)}}
            .embed-title{{color:var(--text);font-weight:700;margin-bottom:6px}}
            .embed-description{{color:var(--text-soft);margin-bottom:6px}}
            .embed-fields{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}}
            .embed-field{{background:rgba(255,255,255,.02);border:1px solid var(--border);border-radius:10px;padding:8px}}
            .embed-field-name{{color:var(--muted);font-weight:600;margin-bottom:4px;font-size:12px}}
            .embed-field-value{{color:var(--text)}}
            .embed-thumbnail{{float:right;margin-left:8px;max-width:90px}}
            .embed-thumbnail img{{width:90px;height:90px;border-radius:8px;border:1px solid var(--border);object-fit:cover}}
            .embed-image img{{max-width:100%;border-radius:10px;border:1px solid var(--border)}}
            .embed-footer{{display:flex;align-items:center;gap:8px;margin-top:6px;font-size:12px;color:var(--muted)}}
            .embed-footer-icon{{width:18px;height:18px;border-radius:50%;border:1px solid var(--border)}}
            .emoji{{width:22px;height:22px;vertical-align:-4px}}

            /* NEW: Inline role badges */
            .badges-inline{{display:flex;gap:6px;align-items:center;margin-top:2px}}
            .tag{{display:inline-flex;align-items:center;gap:6px;padding:2px 8px;border:1px solid var(--border);border-radius:999px;font-size:11px;color:var(--text-soft);background:linear-gradient(180deg,var(--surface-2),var(--surface))}}
            .tag-dot{{width:6px;height:6px;border-radius:999px;background:var(--accent)}}
            .tag--owner .tag-dot{{background:#f59e0b}}
            .tag--admin .tag-dot{{background:#ef4444}}
            .tag--mod .tag-dot{{background:#3b82f6}}
            .tag--architect .tag-dot{{background:#7c3aed}}
            .tag--art .tag-dot{{background:#a78bfa}}
            .tag--ticketmaster .tag-dot{{background:#39ece6}}

            .footer{{border-top:1px solid var(--border);padding:16px 20px 40px;color:var(--muted);text-align:center;background:linear-gradient(0deg,rgba(17,20,28,.85) 0%,rgba(17,20,28,.0) 100%)}}

            @media (max-width:640px){{
              .message{{grid-template-columns:40px 1fr;padding:12px}}
              .message-avatar .avatar{{width:40px;height:40px}}
              .embed-fields{{grid-template-columns:1fr}}
            }}
          </style>
        </head>
        <body>
          <div class="header">
            <div class="header-inner container">
              <h1 class="title"><strong>Ticket #{ticket_number}</strong> — {self.esc(thread_name)}</h1>
              <div class="badges">
                <span class="badge badge--type"><span class="badge-dot"></span>{self.esc(ticket_type)}</span>
                <span class="badge badge--status closed"><span class="badge-dot"></span>Closed</span>
              </div>
            </div>
          </div>
          <div class="wrap container">
        """

    def render_footer(self) -> str:
        now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return f"""</div><div class=\"footer\"><p>Ticket transcript generated on {now_str}</p><p>Powered by <a href=\"https://discord.com\" target=\"_blank\">Discord</a></p></div></body></html>"""

    def render_embed(self, ed: Dict[str, Any]) -> str:
        try:
            title = ed.get("title", ""); desc = ed.get("description", ""); color = ed.get("color", 0x7289DA)
            author = ed.get("author", {}); footer = ed.get("footer", {}); thumb = ed.get("thumbnail", {}); image = ed.get("image", {})
            fields = ed.get("fields", [])
            hexc = f"#{int(color):06x}" if isinstance(color, int) else "#7289da"
            out = f'<div class="embed-container" style="border-left:4px solid {hexc};">'
            if author.get("name"):
                a_name = html.escape(author.get("name")); a_icon = author.get("icon_url", ""); a_url = author.get("url", "")
                out += '<div class="embed-author">'
                if a_icon:
                    out += f'<img class="embed-author-icon" src="{a_icon}" alt="Author">'
                out += f'<span class="embed-author-name">{a_name}</span>' if not a_url else f'<a class="embed-author-name" href="{a_url}" target="_blank">{a_name}</a>'
                out += '</div>'
            if title:
                out += f'<div class="embed-title">{html.escape(title)}</div>'
            if desc:
                out += f'<div class="embed-description">{html.escape(desc)}</div>'
            if thumb.get("url"):
                out += f'<div class="embed-thumbnail"><img src="{thumb["url"]}" alt="Thumb"></div>'
            if fields:
                out += '<div class="embed-fields">'
                for f in fields:
                    name = f.get("name", ""); val = f.get("value", ""); inline = f.get("inline", False)
                    cls = "embed-field-inline" if inline else "embed-field"
                    out += f'<div class="{cls}"><div class="embed-field-name">{html.escape(name)}</div><div class="embed-field-value">{html.escape(val)}</div></div>'
                out += '</div>'
            if image.get("url"):
                out += f'<div class="embed-image"><img src="{image["url"]}" alt="Embed Image"></div>'
            if footer.get("text"):
                ftext = html.escape(footer.get("text")); ficon = footer.get("icon_url", "")
                out += '<div class="embed-footer">'
                if ficon:
                    out += f'<img class="embed-footer-icon" src="{ficon}" alt="Footer Icon">'
                out += f'<span class="embed-footer-text">{ftext}</span></div>'
            out += '</div>'
            return out
        except Exception as e:
            logger.error(f"Embed render error: {e}")
            return '<div class="embed-container"><div class="embed-description">Error rendering embed</div></div>'

    def format_message(
        self,
        display_name: str,
        avatar_url: str,
        content: str,
        timestamp: Any,
        attachment_url: Optional[str],
        embed_data: Optional[Any],
        replied: Optional[Dict[str, Any]],
        badges: Optional[List[str]] = None,
        username_color: Optional[str] = None,
        **_: Any,
    ) -> str:
        content = self.emoji_html(self.esc(content))
        display_name = self.esc(display_name)
        try:
            ts = timestamp if isinstance(timestamp, dt.datetime) else dt.datetime.fromisoformat(str(timestamp))
            tstr = ts.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            tstr = str(timestamp)

        safe_color = self.safe_hex(username_color)  # sanitize inline color
        color_attr = f' style="color:{safe_color}"' if safe_color else ""

        parts: List[str] = []
        parts.append(f"""
        <div class="message">
          <div class="message-avatar">
            <img class="avatar" src="{avatar_url}" alt="Avatar">
          </div>
          <div class="message-content">
            <div class="message-header">
              <span class="username"{color_attr}>{display_name}</span>
              <span class="timestamp">{tstr}</span>
            </div>
        """)

        if badges:
            parts.append('<div class="badges-inline">')
            for b in badges:
                cls = b.lower()
                parts.append(f'<span class="tag tag--{cls}"><span class="tag-dot"></span>{self.esc(b)}</span>')
            parts.append('</div>')

        if replied:
            rtxt = self.esc(replied.get("content", "") or "")
            if len(rtxt) > 60:
                rtxt = rtxt[:57] + "..."
            rauth = self.esc(replied.get("display_name", "Unknown"))
            parts.append(f"""
            <div class="reply">
              <div class="reply-bar"></div>
              <div class="reply-inner">
                <span class="reply-author">{rauth}</span>
                <span class="reply-text">{rtxt}</span>
              </div>
            </div>
            """)

        parts.append(f'<div class="message-body-text">{content}</div>')

        if attachment_url:
            ext = attachment_url.lower().rsplit(".", 1)[-1] if "." in attachment_url else ""
            if ext in {"jpg", "jpeg", "png", "gif", "webp"}:
                parts.append(f"""
                <div class="message-attachment">
                  <img class="attachment-image" src="{attachment_url}" alt="Image">
                </div>
                """)
            else:
                fname = attachment_url.split("/")[-1]
                parts.append(f"""
                <div class="message-attachment">
                  <a class="attachment-link" href="{attachment_url}" target="_blank">{self.esc(fname)}</a>
                </div>
                """)

        if embed_data:
            for ed in embed_data:
                parts.append(self.render_embed(ed))

        parts.append("</div></div>")
        return "".join(parts)
