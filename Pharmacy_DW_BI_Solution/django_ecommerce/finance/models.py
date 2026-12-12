from decimal import Decimal
from django.db import models
from django.utils import timezone
from shop.models import Customer, Order


class MonthlySnapshot(models.Model):
    annee_mois = models.CharField(max_length=7, unique=True)  # YYYY-MM
    revenue_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    revenue_ht = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    collected_payments = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    cash_inflows = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    cash_outflows = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    gross_margin_covered = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    revenue_ht_covered = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    sales_count = models.IntegerField(default=0)
    below_cost_lines = models.IntegerField(default=0)

    class Meta:
        ordering = ['annee_mois']

    def __str__(self):
        return self.annee_mois

    @property
    def net_cash_flow(self):
        return self.cash_inflows - self.cash_outflows

    @property
    def collection_rate_pct(self):
        if not self.revenue_ttc:
            return Decimal('0.0')
        return round((self.collected_payments / self.revenue_ttc) * Decimal('100'), 1)


class TreasuryMovement(models.Model):
    AUDIT_CHOICES = [
        ('Normal', 'Normal'),
        ('Annulé / Supprimé', 'Annulé / Supprimé'),
        ('Montant Élevé (>= 5 000)', 'Montant Élevé (>= 5 000)'),
        ('Micro-mouvement (< 1)', 'Micro-mouvement (< 1)'),
    ]

    treasury_payment_id = models.CharField(max_length=64, unique=True)
    movement_date = models.DateField(default=timezone.localdate, db_index=True)
    caisse_name = models.CharField(max_length=80, default='Caisse 3')
    payment_mode = models.CharField(max_length=60, default='Carte Bancaire')
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name='treasury_movements')
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name='treasury_movements')
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    type_operation = models.CharField(max_length=60, default='Vente (Encaissement)')
    sens_flux = models.CharField(max_length=30, default='Encaissement')
    est_achat = models.BooleanField(default=False)
    est_operation_caisse = models.BooleanField(default=True)
    est_supprime = models.BooleanField(default=False, db_index=True)
    audit_flag = models.CharField(max_length=40, choices=AUDIT_CHOICES, default='Normal', db_index=True)
    description = models.CharField(max_length=255, blank=True, default='')
    reference = models.CharField(max_length=120, blank=True, default='')
    source = models.CharField(max_length=20, default='WEB_ECOMMERCE')

    class Meta:
        ordering = ['-movement_date', '-id']

    @staticmethod
    def compute_audit_flag(est_supprime: bool, montant: Decimal) -> str:
        if est_supprime:
            return 'Annulé / Supprimé'
        abs_amt = abs(Decimal(montant))
        if abs_amt >= Decimal('5000'):
            return 'Montant Élevé (>= 5 000)'
        if Decimal('0') < abs_amt < Decimal('1'):
            return 'Micro-mouvement (< 1)'
        return 'Normal'

    def save(self, *args, **kwargs):
        self.sens_flux = 'Décaissement' if self.est_achat or self.montant < 0 else 'Encaissement'
        self.audit_flag = self.compute_audit_flag(self.est_supprime, self.montant)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.movement_date} | {self.type_operation} | {self.montant} [{self.audit_flag}]"


class PaymentRecord(models.Model):
    payment_id = models.CharField(max_length=64, unique=True)
    payment_date = models.DateField(default=timezone.localdate, db_index=True)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments')
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments')
    payment_mode = models.CharField(max_length=60, default='Carte Bancaire')
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    montant_utilise = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    est_achat = models.BooleanField(default=False)
    type_paiement = models.CharField(max_length=60, default='Encaissement Client')
    est_dans_tresorerie = models.BooleanField(default=True)
    est_supprime = models.BooleanField(default=False)
    reference = models.CharField(max_length=120, blank=True, default='')
    source = models.CharField(max_length=20, default='WEB_ECOMMERCE')

    class Meta:
        ordering = ['-payment_date', '-id']

    def __str__(self):
        return f"{self.payment_date} | {self.type_paiement} | {self.montant}"
