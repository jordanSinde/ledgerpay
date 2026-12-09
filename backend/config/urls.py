from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core import admin_api, api, lab_api

v1 = [
    path("auth/csrf/", api.csrf),
    path("auth/register/", api.register),
    path("auth/login/", api.sign_in),
    path("auth/logout/", api.sign_out),
    path("me/", api.me),
    path("me/password/", api.password),
    path("me/pin/", api.pin),
    path("me/sessions/", api.sessions),
    path("me/sessions/<uuid:pk>/", api.session_delete),
    path("wallet/", api.wallet),
    path("wallet/summary/", api.summary),
    path("beneficiaries/lookup/", api.lookup),
    path("beneficiaries/", api.beneficiaries),
    path("beneficiaries/favorites/<uuid:pk>/", api.favorite),
    path("operations/", api.operations),
    path("operations/<uuid:pk>/", api.operation_status),
    path("operations/<uuid:pk>/confirm/", api.confirm),
    path("transactions/", api.history),
    path("transactions/export/", api.export_csv),
    path("transactions/<uuid:pk>/", api.detail),
    path("transactions/<uuid:pk>/receipt/", api.receipt),
    path("admin/overview/", admin_api.overview),
    path("admin/users/", admin_api.wallets),
    path("admin/users/<uuid:pk>/", admin_api.wallet_detail),
    path("admin/wallets/", admin_api.wallets),
    path("admin/wallets/<uuid:pk>/", admin_api.wallet_detail),
    path("admin/wallets/<uuid:pk>/suspend/", admin_api.suspend),
    path("admin/wallets/<uuid:pk>/reactivate/", admin_api.reactivate),
    path("admin/transactions/", admin_api.transactions),
    path("admin/transactions/<uuid:pk>/", admin_api.transaction_detail),
    path("admin/transactions/<uuid:pk>/reverse/", admin_api.reverse),
    path("admin/ledger/", admin_api.ledger),
    path("admin/audit/", admin_api.audit),
    path("admin/reconciliation/", admin_api.reports),
    path("admin/reconciliation/run/", admin_api.run_report),
    path("lab/runs/", lab_api.runs),
    path("lab/runs/<uuid:pk>/", lab_api.detail),
]
urlpatterns = [
    path("api/v1/", include(v1)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema")),
]
