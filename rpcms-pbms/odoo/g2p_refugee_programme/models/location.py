import logging

from odoo import api, fields, models

from .rpcms_db import rows

_logger = logging.getLogger(__name__)


class G2PRefugeeLocation(models.Model):
    """A place from the RPCMS Master Data geo hierarchy.

    A COPY for picking target locations in PBMS; Master Data is the authority.
    `code` is what both systems store (e.g. UG-WN-YUM-BDB); `name` is shown.
    """

    _name = "g2p.refugee.location"
    _description = "RPCMS location (from Master Data)"
    _rec_name = "complete_name"
    _order = "complete_name"

    code = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    level = fields.Selection(
        [("region", "Region"), ("district", "District"),
         ("settlement", "Settlement"), ("zone", "Zone / Block")], required=True)
    parent_id = fields.Many2one("g2p.refugee.location", ondelete="cascade")
    complete_name = fields.Char(compute="_compute_complete_name", store=True, recursive=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [("code_unique", "unique(code)", "Location codes are unique.")]

    @api.depends("name", "parent_id.complete_name")
    def _compute_complete_name(self):
        for rec in self:
            rec.complete_name = (f"{rec.parent_id.complete_name} › {rec.name}"
                                 if rec.parent_id else rec.name)

    def is_within(self, codes):
        """True if this place is one of `codes` or inside one of them."""
        self.ensure_one()
        node = self
        while node:
            if node.code in codes:
                return True
            node = node.parent_id
        return False

    @api.model
    def rpcms_sync_from_master_data(self):
        """Upsert every location from Master Data; archive the ones that left."""
        data = rows("RPCMS_MASTER_DATA_DSN",
                    "select v.level_value_id as code, v.level_value_mnemonic as name, "
                    "l.level_mnemonic as level, v.parent_level_value_id as parent "
                    "from g2p_geo_level_values v join g2p_geo_levels l on l.level_id = v.level_id")
        levels = dict(self._fields["level"].selection)
        data = [d for d in data if d["level"] in levels]
        existing = {r.code: r for r in self.with_context(active_test=False).search([])}
        for d in sorted(data, key=lambda d: list(levels).index(d["level"])):
            vals = {"name": d["name"], "level": d["level"], "active": True}
            rec = existing.get(d["code"])
            if rec:
                rec.write(vals)
            else:
                existing[d["code"]] = self.create({"code": d["code"], **vals})
        for d in data:
            if d["parent"] and d["parent"] in existing:
                existing[d["code"]].parent_id = existing[d["parent"]]
        seen = {d["code"] for d in data}
        stale = self.browse([r.id for c, r in existing.items() if c not in seen and r.active])
        stale.write({"active": False})
        _logger.info("RPCMS locations synced: %s from Master Data", len(data))
        return True

    def action_sync(self):
        self.rpcms_sync_from_master_data()
        return {"type": "ir.actions.client", "tag": "reload"}
