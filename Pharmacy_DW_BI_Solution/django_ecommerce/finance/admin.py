from django.contrib import admin
from .models import MonthlySnapshot, TreasuryMovement, PaymentRecord


@admin.register(MonthlySnapshot)
class MonthlySnapshotAdmin(admin.ModelAdmin):
    list_display = ('annee_mois', 'revenue_ttc', 'collected_payments', 'cash_inflows', 'cash_outflows', 'gross_margin_covered', 'sales_count', 'below_cost_lines')


@admin.register(TreasuryMovement)
class TreasuryMovementAdmin(admin.ModelAdmin):
    list_display = ('movement_date', 'type_operation', 'montant', 'caisse_name', 'payment_mode', 'audit_flag', 'est_supprime', 'source')
    list_filter = ('audit_flag', 'type_operation', 'caisse_name', 'est_supprime', 'source')
    search_fields = ('treasury_payment_id', 'description', 'reference', 'customer__nom_client')


@admin.register(PaymentRecord)
class PaymentRecordAdmin(admin.ModelAdmin):
    list_display = ('payment_id', 'payment_date', 'type_paiement', 'montant', 'payment_mode', 'est_dans_tresorerie', 'est_supprime', 'source')
    list_filter = ('type_paiement', 'est_dans_tresorerie', 'est_supprime', 'source')
