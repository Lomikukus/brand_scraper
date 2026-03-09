from __future__ import annotations

from datetime import UTC, datetime
import re


def _email_shell(body_html: str, css: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset=\"utf-8\" />
<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
<style>{css}</style>
</head>
<body style=\"margin:0;padding:0;background:#f3f4f6;\">
  <table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"background:#f3f4f6;padding:24px 0;\">
    <tr>
      <td align=\"center\">
        <table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"600\" style=\"max-width:600px;background:#ffffff;\">
          <tr>
            <td style=\"padding:24px;\">{body_html}</td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""



def _inline_with_juice(html: str) -> str:
    """Try multiple juice-compatible APIs, then fallback to premailer."""
    try:
        import juice  # type: ignore

        if hasattr(juice, "juice") and callable(juice.juice):
            return juice.juice(html)
        if hasattr(juice, "inline_content") and callable(juice.inline_content):
            return juice.inline_content(html)
    except Exception:
        pass

    from premailer import transform

    return transform(html, remove_classes=False)



def export_email_html(html: str, css: str) -> dict[str, str]:
    safe_html = html or ""
    safe_css = css or ""
    combined = _email_shell(safe_html, safe_css)
    inlined = _inline_with_juice(combined)

    # Cleanup remaining style tags if inliner leaves them behind.
    inlined = re.sub(r"<style[^>]*>.*?</style>", "", inlined, flags=re.IGNORECASE | re.DOTALL)

    filename = f"email-export-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.html"
    return {"inlined_html": inlined, "filename": filename}
