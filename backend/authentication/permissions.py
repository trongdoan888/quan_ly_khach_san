from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import RolePermission, User

R, F, S, A, H, HR, O = 'receptionist', 'fom', 'sale', 'accountant', 'housekeeping', 'hr', 'owner'

# module: (roles that may read, roles that may write). Admin always may; user accounts are admin only.
DEFAULTS = {
    'reservations': ([R, F, S, A, O], [R, F, S]),
    'customers': ([R, F, S, A, O], [R, F, S]),
    'rooms': ([R, F, S, H, O], []),
    'room_status': ([R, F, H], [R, F, H]),
    'resources': ([R, F, S, O], [F]),
    'blockages': ([R, F, S], [R, F]),
    'pricing': ([F, O], []),
    'quotes': ([F, S, A, O], [F, S]),
    'contracts': ([R, F, S, A, O], [F, S]),
    'payments': ([R, F, A, O], [R, A]),
    'services': ([R, F, A], [R, F, A]),
    'invoices': ([F, S, A, O], [A]),
    'commissions': ([F, S, A, O], [F, A]),
    'reports': ([R, F, S, A, HR, O], []),
    'daily_close': ([F, A, O], [F, A]),
    'approvals': ([R, F, S, A, O], [R, F, S, A]),
    'alerts': ([R, F, A, O], [R, F]),
    'audit': ([F, A, HR, O], []),
    'conflicts': ([F], [F]),
    'rules': ([F, O], [F]),
    'ota': ([], []),
}
APPROVERS = ['admin', F, O]
ROLES = [r for r, _ in User.ROLE_CHOICES]


def permissions_for(role):
    """{module: [can_read, can_write]} after the admin's overrides."""
    if role == 'admin':
        return {module: [True, True] for module in DEFAULTS}
    result = {module: [role in read, role in write] for module, (read, write) in DEFAULTS.items()}
    for row in RolePermission.objects.filter(role=role):
        if row.module in result:
            result[row.module] = [row.can_read, row.can_write]
    return result


def allowed(user, module, write=False):
    return user.is_authenticated and permissions_for(user.role)[module][1 if write else 0]


def can(module):
    """Permission class: safe methods need the read right, the others the write right."""
    class ModulePermission(BasePermission):
        def has_permission(self, request, view):
            return allowed(request.user, module, request.method not in SAFE_METHODS)
    return ModulePermission


def only(*names):
    """Fixed rights that the permission screen cannot change (admin is always included)."""
    class FixedRole(BasePermission):
        def has_permission(self, request, view):
            return request.user.is_authenticated and request.user.role in ('admin', *names)
    return FixedRole
