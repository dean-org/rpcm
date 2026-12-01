"""Assigning registered households to a partner, then to a programme.

Two decisions that used to be made on the import screen, for a whole file at
once. They are coordination decisions about part of a file, often taken days
later and sometimes about households no file ever carried, so they belong over
the register rather than over an upload. See service.py for the long version.
"""

from .controller import RpcmsAssignmentController
from .models import AssignmentKind, G2PRpcmsAssignment
from .service import AssignmentError, RpcmsAssignmentService

__all__ = [
    "AssignmentError",
    "AssignmentKind",
    "G2PRpcmsAssignment",
    "RpcmsAssignmentController",
    "RpcmsAssignmentService",
]
