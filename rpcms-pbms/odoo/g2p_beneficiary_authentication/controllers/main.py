from markupsafe import escape

from odoo import http
from odoo.http import request

from ..models.provider import CALLBACK_PATH

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
{refresh}<style>
body{{font-family:system-ui,sans-serif;display:flex;justify-content:center;margin-top:12vh;color:#222}}
.box{{max-width:34rem;padding:1.5rem 2rem;border-radius:10px;border:1px solid #ddd}}
.ok{{border-color:#3c9a5f;background:#eef8f1}} .no{{border-color:#c0392b;background:#fbeeee}}
h1{{font-size:1.3rem;margin:0 0 .6rem}} dl{{display:grid;grid-template-columns:auto 1fr;gap:.2rem 1rem}}
dt{{color:#666}} a{{color:#1a5fb4}}</style></head><body><div class="box {cls}">
<h1>{title}</h1><dl>{rows}</dl><p>{footer}</p></div></body></html>"""


class BeneficiaryAuthController(http.Controller):
    @http.route(CALLBACK_PATH, type="http", auth="user", methods=["GET"], csrf=False)
    def callback(self, state=None, code=None, error=None, error_description=None, **_kw):
        Tx = request.env["g2p.beneficiary.auth.transaction"]
        tx = Tx._find_pending(state) if state else Tx.browse()
        if not tx or tx.user_id != request.env.user:
            return self._page(False, "Authentication not recognised",
                              [("Why", "This answer does not belong to an authentication you "
                                       "started, or it took too long. Start again.")], "/web")
        tx = tx._finish(code=code, error=error, error_description=error_description)
        rows = [("Beneficiary", tx.expected_subject), ("For", tx.record_name or "")]
        if tx.state == "success":
            rows += [("Reference", tx.reference), ("Method", tx.acr or ""),
                     ("Valid for", f"{tx.provider_id.validity_minutes} minutes")]
            return self._page(True, "Authenticated", rows, tx.return_url or "/web", auto=True)
        rows.append(("Why", tx.failure_reason or ""))
        return self._page(False, "Not authenticated", rows, tx.return_url or "/web")

    def _page(self, ok, title, rows, back, auto=False):
        body = PAGE.format(
            title=escape(title), cls="ok" if ok else "no",
            refresh=f'<meta http-equiv="refresh" content="2;url={escape(back)}">' if auto else "",
            rows="".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in rows),
            footer=(f'Returning… <a href="{escape(back)}">continue</a>' if auto
                    else f'<a href="{escape(back)}">Back</a>'))
        return request.make_response(body, headers=[("Content-Type", "text/html; charset=utf-8")])
