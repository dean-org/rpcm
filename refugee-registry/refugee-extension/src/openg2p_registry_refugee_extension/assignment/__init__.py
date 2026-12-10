"""Enrolling registered households in programmes; the partners follow from
where each household is (8 Dec 2026).

A household may be in several programmes at once - but never in two of the
same benefit type whose dates overlap. It is a coordination decision about
part of a file, often taken days later and sometimes about households no file
ever carried, so it belongs over the register rather than over an upload. See
service.py for the long version.
"""

from .controller import RpcmsAssignmentController
from .models import (
    AssignmentKind,
    EnrolmentStatus,
    G2PRpcmsAssignment,
    G2PRpcmsProgrammeEnrolment,
)
from .service import AssignmentError, RpcmsAssignmentService

__all__ = [
    "AssignmentError",
    "AssignmentKind",
    "EnrolmentStatus",
    "G2PRpcmsAssignment",
    "G2PRpcmsProgrammeEnrolment",
    "RpcmsAssignmentController",
    "RpcmsAssignmentService",
]
