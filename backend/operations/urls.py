from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
for prefix, viewset in [
    ('blockages', views.BlockageViewSet), ('prices', views.DynamicPriceViewSet),
    ('policies', views.PolicyViewSet), ('contracts', views.ContractViewSet),
    ('allotments', views.AllotmentViewSet), ('payments', views.PaymentViewSet),
    ('invoices', views.InvoiceViewSet), ('ota-configs', views.OTAConfigViewSet),
    ('sync-logs', views.SyncLogViewSet), ('conflicts', views.ConflictViewSet),
    ('audit-logs', views.AuditLogViewSet), ('alerts', views.AlertViewSet), ('users', views.UserViewSet),
]:
    router.register(prefix, viewset, basename=prefix)

urlpatterns = router.urls + [
    path('reports/', views.reports),
    path('quote/', views.quote),
    path('room-map/', views.room_map),
    path('ota/webhook/<str:source>/', views.ota_webhook),
]
