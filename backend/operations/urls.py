from django.urls import path
from rest_framework.routers import SimpleRouter

from . import beds24, views

router = SimpleRouter()
for prefix, viewset in [
    ('blockages', views.BlockageViewSet), ('prices', views.DynamicPriceViewSet),
    ('policies', views.PolicyViewSet), ('contracts', views.ContractViewSet),
    ('allotments', views.AllotmentViewSet), ('payments', views.PaymentViewSet),
    ('invoices', views.InvoiceViewSet), ('ota-configs', views.OTAConfigViewSet),
    ('sync-logs', views.SyncLogViewSet), ('conflicts', views.ConflictViewSet),
    ('audit-logs', views.AuditLogViewSet), ('alerts', views.AlertViewSet), ('users', views.UserViewSet),
    ('quotations', views.QuotationViewSet), ('services', views.ServiceViewSet),
    ('approvals', views.ApprovalViewSet), ('daily-closes', views.DailyCloseViewSet),
]:
    router.register(prefix, viewset, basename=prefix)

urlpatterns = router.urls + [
    path('reports/', views.reports),
    path('export/', views.export),
    path('rules/', views.rules),
    path('staff/', views.staff_list),
    path('rules/<str:key>/', views.rule_detail),
    path('permissions/', views.permissions_matrix),
    path('quote/', views.quote),
    path('room-map/', views.room_map),
    path('ota/beds24/', beds24.webhook),
    path('ota/webhook/<str:source>/', views.ota_webhook),
]
