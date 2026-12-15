"""Bulk household import: any CSV, mapped onto the form, then checked and
authenticated one record at a time.

  fields.py      what a column can be mapped ONTO - read from the form's own
                 configuration, so the import has no column list of its own
  contract.py    the shape check, the mapping, and the form's rules. Pure:
                 no database, no network
  models.py      the staging tables and the saved mappings
  service.py     staging, the sequential ProGres pass, and submission through
                 the platform's own intake service. The programme and the
                 registering partner are NOT here any more - see ../assignment
  controller.py  the HTTP surface

See service.py for why this sits in front of the platform's own import worker
rather than using it.
"""

from .contract import ASSIGNED_LATER, Issue, RecordDraft, template_csv
from .controller import RpcmsHouseholdImportController
from .fields import GROUP_BY, ImportField, fields_from_sections, for_import
from .models import (
    BatchState,
    G2PRpcmsImportBatch,
    G2PRpcmsImportHousehold,
    G2PRpcmsImportMapping,
    G2PRpcmsImportMember,
    HouseholdState,
)
from .service import RpcmsBulkImportService

__all__ = [
    "ASSIGNED_LATER",
    "GROUP_BY",
    "BatchState",
    "G2PRpcmsImportBatch",
    "G2PRpcmsImportHousehold",
    "G2PRpcmsImportMapping",
    "G2PRpcmsImportMember",
    "HouseholdState",
    "ImportField",
    "Issue",
    "RecordDraft",
    "RpcmsBulkImportService",
    "RpcmsHouseholdImportController",
    "fields_from_sections",
    "for_import",
    "template_csv",
]
