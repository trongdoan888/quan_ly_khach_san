from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'admin'


class NotAccountant(IsAuthenticated):
    """Rooms and availability: accountants have no access."""
    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.role != 'accountant'


class ReadOnlyForAccountant(IsAuthenticated):
    """Bookings and customers: accountants can only read."""
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method in SAFE_METHODS or request.user.role != 'accountant'
        )


def roles(read=(), write=()):
    """Permission class: admin always; others by safe (read) vs unsafe (write) method."""
    class RolePermission(BasePermission):
        def has_permission(self, request, view):
            user = request.user
            allowed = read if request.method in SAFE_METHODS else write
            return user.is_authenticated and (user.role == 'admin' or user.role in allowed)
    return RolePermission
