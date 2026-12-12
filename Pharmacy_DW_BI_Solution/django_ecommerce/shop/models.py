from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone


class ProductFamily(models.Model):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=130, unique=True)
    accent_color = models.CharField(max_length=20, default='#059669')
    historical_revenue_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    historical_qty = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    sku_count = models.IntegerField(default=0)

    class Meta:
        ordering = ['-historical_revenue_ttc', 'name']

    def __str__(self):
        return self.name

    @property
    def image_static_path(self):
        n = (self.name or '').upper()
        if 'COMPLEMENT' in n or 'COMPRIME' in n:
            return 'images/fam_complements.jpg'
        if 'POMMADE' in n or 'ACCESSOIRE' in n or 'OPH' in n or 'SUPPO' in n:
            return 'images/fam_pommade_accessoire.jpg'
        if 'NATURE' in n or 'ANIMAL' in n:
            return 'images/fam_nature.jpg'
        if 'HORS' in n or 'XEN' in n:
            return 'images/prod_serum_emerald.jpg'
        return 'images/fam_toilette.jpg'


class Product(models.Model):
    dw_product_key = models.IntegerField(null=True, blank=True, db_index=True)
    code = models.CharField(max_length=80, unique=True)
    designation = models.CharField(max_length=255, db_index=True)
    family = models.ForeignKey(ProductFamily, on_delete=models.PROTECT, related_name='products')
    brand = models.CharField(max_length=120, default='Générique')
    prix_achat_ht = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    prix_vente_ht = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal('0.000'))
    taux_tva = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('19.00'))
    prix_vente_ttc = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal('0.000'))
    unite = models.CharField(max_length=40, default='Unité')
    est_catalogue = models.BooleanField(default=True)
    quantite_stock = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    quantite_alerte = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('5.00'))
    total_sold_qty = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    total_sold_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    is_featured = models.BooleanField(default=False)

    class Meta:
        ordering = ['-total_sold_ttc', 'designation']

    def __str__(self):
        return f"{self.designation} ({self.code})"

    @property
    def margin_unit_ht(self):
        if self.prix_achat_ht is None:
            return None
        return self.prix_vente_ht - self.prix_achat_ht

    @property
    def margin_pct(self):
        if self.prix_achat_ht is None or not self.prix_vente_ht:
            return None
        return round(((self.prix_vente_ht - self.prix_achat_ht) / self.prix_vente_ht) * Decimal('100'), 1)

    @property
    def is_low_stock(self):
        return self.quantite_stock <= self.quantite_alerte and self.quantite_stock > 0

    @property
    def image_static_path(self):
        txt = f"{self.designation} {self.brand}".lower()
        if any(k in txt for k in ('serum', 'sérum', 'creme', 'crème', 'collag', 'hyalur', 'anti', 'soin', 'bave', 'visage')):
            return 'images/prod_serum_emerald.jpg'
        if any(k in txt for k in ('comprim', 'gelul', 'gélul', 'vitam', 'mag', 'omega', 'sirop', 'caps', 'aktiv', 'bioherbs', 'lactibiane', 'fort')):
            return 'images/fam_complements.jpg'
        if any(k in txt for k in ('pommade', 'spray', 'thermo', 'pansement', 'bain', 'tetine', 'tétine', 'brosse', 'bebe', 'bébé', 'couche', 'accessoire')):
            return 'images/fam_pommade_accessoire.jpg'
        if any(k in txt for k in ('huile', 'nature', 'bio ', 'camomille', 'tisane', 'infusion', 'essentiel', 'baume')):
            return 'images/fam_nature.jpg'
        return self.family.image_static_path


class Customer(models.Model):
    dw_client_key = models.IntegerField(null=True, blank=True, db_index=True)
    code_client = models.CharField(max_length=60, unique=True)
    nom_client = models.CharField(max_length=200, db_index=True)
    ville = models.CharField(max_length=120, default='Inconnu')
    region = models.CharField(max_length=120, default='Inconnu')
    pays = models.CharField(max_length=80, default='France')
    latitude = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True)
    segment_client = models.CharField(max_length=80, default='Particulier')
    est_identifie = models.BooleanField(default=True)
    solde_actuel = models.DecimalField(max_digits=14, decimal_places=3, default=Decimal('0.000'))
    email = models.EmailField(blank=True, default='')
    historical_orders = models.IntegerField(default=0)
    historical_revenue_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    class Meta:
        ordering = ['-historical_revenue_ttc', 'nom_client']

    def __str__(self):
        return f"{self.nom_client} ({self.ville})"


class Order(models.Model):
    DOC_TYPES = [
        ('FactureClient', 'Facture Client'),
        ('VenteComptoir', 'Vente Comptoir (POS)'),
    ]
    PAYMENT_MODES = [
        ('Carte Bancaire', 'Carte Bancaire'),
        ('Chèque', 'Chèque'),
        ('Virement / Autre', 'Virement / Autre'),
        ('Espèces', 'Espèces'),
        ('Crédit Client', 'Crédit Client (Différé)'),
        ('Jetons / Bon', 'Jetons / Bon'),
    ]
    STATUS_CHOICES = [
        ('PAYE', 'Payé'),
        ('PARTIEL', 'Partiellement Payé'),
        ('EN_ATTENTE', 'En Attente (Crédit)'),
        ('ANNULE', 'Annulé'),
    ]
    SOURCE_CHOICES = [
        ('WEB_ECOMMERCE', 'E-Commerce Web'),
        ('DW_IMPORT', 'Data Warehouse Paravita'),
    ]

    order_number = models.CharField(max_length=60, unique=True)
    dw_document_id = models.CharField(max_length=80, blank=True, default='')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='orders')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='created_orders'
    )
    doc_type = models.CharField(max_length=30, choices=DOC_TYPES, default='FactureClient')
    payment_mode = models.CharField(max_length=40, choices=PAYMENT_MODES, default='Carte Bancaire')
    caisse_name = models.CharField(max_length=60, default='Caisse 3')
    order_date = models.DateTimeField(default=timezone.now, db_index=True)
    discount_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'))
    montant_brut_ht = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    montant_remise = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    montant_net_ht = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    montant_tva = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    montant_ttc = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    marge_brute_catalog = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    est_chiffre_affaires_valide = models.BooleanField(default=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PAYE')
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default='WEB_ECOMMERCE')
    notes = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-order_date', '-id']

    def __str__(self):
        return f"{self.order_number} — {self.customer.nom_client} ({self.montant_ttc})"

    @property
    def has_below_cost_items(self):
        return any((item.marge_brute is not None and item.marge_brute < 0) for item in self.items.all())


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='order_items')
    designation_snapshot = models.CharField(max_length=255)
    quantite = models.DecimalField(max_digits=10, decimal_places=2)
    prix_unitaire_ht = models.DecimalField(max_digits=12, decimal_places=3)
    prix_achat_ht = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    taux_tva = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('19.00'))
    taux_remise = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'))
    montant_brut_ht = models.DecimalField(max_digits=14, decimal_places=2)
    montant_remise = models.DecimalField(max_digits=14, decimal_places=2)
    montant_net_ht = models.DecimalField(max_digits=14, decimal_places=2)
    montant_tva = models.DecimalField(max_digits=14, decimal_places=2)
    montant_ttc = models.DecimalField(max_digits=14, decimal_places=2)
    marge_brute = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return f"{self.designation_snapshot} x {self.quantite}"


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('ADMIN', 'Administrateur'),
        ('MANAGER', 'Manager Finance'),
        ('CLIENT', 'Client Boutique'),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='CLIENT', db_index=True)
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name='user_accounts'
    )
    job_title = models.CharField(max_length=100, blank=True, default='')

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"
