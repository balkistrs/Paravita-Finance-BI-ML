from django.urls import path
from . import views

app_name = 'finance'

urlpatterns = [
    path('', views.cockpit, name='cockpit'),
    path('treasury/', views.treasury_audit, name='treasury'),
    path('treasury/toggle-cancel/<int:pk>/', views.toggle_treasury_cancel, name='toggle_treasury_cancel'),
    path('margins/', views.margins_control, name='margins'),
    path('geography/', views.customer_geography, name='geography'),
    path('powerbi/', views.powerbi_gallery, name='powerbi_gallery'),
    path('python-bi/', views.python_bi_project_view, name='python_bi'),
    path('python-bi/img/<str:chart_id>.png', views.python_bi_chart_png, name='python_bi_img'),
    path('ml-bi/', views.ml_bi_presentation, name='ml_bi'),
    path('risk/', views.risk_ai_study, name='risk_ai'),
    path('report/', views.failure_report_view, name='failure_report'),
    path('data-entry/', views.data_entry_view, name='data_entry'),
    path('export/treasury.csv', views.export_treasury_csv, name='export_treasury_csv'),
    path('export/orders.csv', views.export_orders_csv, name='export_orders_csv'),
    path('export/ml-powerbi/', views.export_ml_powerbi, name='export_ml_powerbi'),
    path('bi-chart/<str:chart_id>.svg', views.bi_chart_svg, name='bi_chart_svg'),
    path('bi-code/<str:chart_id>/', views.bi_chart_code_api, name='bi_chart_code'),
    path('api/summary/', views.api_summary, name='api_summary'),
    path('api/bi-charts/', views.api_bi_charts, name='api_bi_charts'),
    path('api/risk/', views.api_risk_summary, name='api_risk_summary'),
]
