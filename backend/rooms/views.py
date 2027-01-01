from rest_framework import generics, status, filters
from rest_framework.decorators import api_view, permission_classes
from authentication.permissions import allowed, can
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Q
from operations.views import Audited
from .models import Room, RoomType
from .serializers import RoomSerializer, RoomTypeSerializer, RoomSearchSerializer


class RoomsRead(IsAuthenticated):
    """Reading needs the 'rooms' right; each write checks its own right."""
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method not in ('GET', 'HEAD', 'OPTIONS') or allowed(request.user, 'rooms'))


class RoomTypeListCreateView(Audited, generics.ListCreateAPIView):
    permission_classes = [RoomsRead]
    queryset = RoomType.objects.all()
    serializer_class = RoomTypeSerializer
    pagination_class = None  # Disable pagination for room types
    
    def perform_create(self, serializer):
        # Only admins can create room types
        if not allowed(self.request.user, 'resources', write=True):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You may not create room types")
        super().perform_create(serializer)


class RoomTypeDetailView(Audited, generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [can('resources')]
    queryset = RoomType.objects.all()
    serializer_class = RoomTypeSerializer


class RoomListCreateView(Audited, generics.ListCreateAPIView):
    permission_classes = [RoomsRead]
    queryset = Room.objects.select_related('room_type').all()
    serializer_class = RoomSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['room_type', 'status', 'floor', 'capacity']
    search_fields = ['room_number', 'description']
    ordering_fields = ['room_number', 'price_per_night', 'floor']
    ordering = ['room_number']
    
    def perform_create(self, serializer):
        # Only admins can create rooms
        if not allowed(self.request.user, 'resources', write=True):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You may not create rooms")
        super().perform_create(serializer)


class RoomDetailView(Audited, generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [RoomsRead]
    queryset = Room.objects.select_related('room_type').all()
    serializer_class = RoomSerializer
    
    def perform_update(self, serializer):
        # Only admins can update rooms
        user = self.request.user
        status_only = set(self.request.data) == {'status'}
        if not (allowed(user, 'resources', write=True) or status_only and allowed(user, 'room_status', write=True)):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You may not update this room")
        super().perform_update(serializer)
    
    def perform_destroy(self, instance):
        # Only admins can delete rooms
        if not allowed(self.request.user, 'resources', write=True):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You may not delete rooms")
        super().perform_destroy(instance)


@api_view(['GET'])
@permission_classes([can('rooms')])
def room_search(request):
    """
    Advanced room search with multiple filters
    """
    serializer = RoomSearchSerializer(data=request.query_params)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    queryset = Room.objects.select_related('room_type').all()
    
    # Apply filters
    data = serializer.validated_data
    
    if data.get('room_type'):
        queryset = queryset.filter(room_type_id=data['room_type'])
    
    if data.get('min_price'):
        queryset = queryset.filter(price_per_night__gte=data['min_price'])
    
    if data.get('max_price'):
        queryset = queryset.filter(price_per_night__lte=data['max_price'])
    
    if data.get('min_capacity'):
        queryset = queryset.filter(capacity__gte=data['min_capacity'])
    
    if data.get('max_capacity'):
        queryset = queryset.filter(capacity__lte=data['max_capacity'])
    
    if data.get('status'):
        queryset = queryset.filter(status=data['status'])
    
    if data.get('room_number'):
        queryset = queryset.filter(room_number__icontains=data['room_number'])
    
    serializer = RoomSerializer(queryset, many=True)
    return Response(serializer.data)