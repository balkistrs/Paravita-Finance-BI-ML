from django.contrib import admin
from .models import ProductFamily, Product, Customer, Order, OrderItem


@admin.register(ProductFamily)
class ProductFamilyAdmin(admin.ModelAdmin):
    list_display = ('name', 'sku_count', 'historical_qty', 'historical_revenue_ttc')
    search_fields = ('name',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('code', 'designation', 'family', 'brand', 'prix_vente_ttc', 'prix_achat_ht', 'quantite_stock', 'est_catalogue')
    list_filter = ('family', 'est_catalogue', 'is_featured')
    search_fields = ('code', 'designation', 'brand')


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('code_client', 'nom_client', 'ville', 'region', 'segment_client', 'historical_orders', 'historical_revenue_ttc', 'solde_actuel')
    list_filter = ('segment_client', 'region', 'est_identifie')
    search_fields = ('code_client', 'nom_client', 'ville')


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'order_date', 'customer', 'doc_type', 'payment_mode', 'montant_ttc', 'marge_brute_catalog', 'status', 'source')
    list_filter = ('source', 'doc_type', 'payment_mode', 'status')
    search_fields = ('order_number', 'customer__nom_client')
    inlines = [OrderItemInline]
