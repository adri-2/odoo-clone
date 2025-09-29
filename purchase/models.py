import uuid
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from partner.models import Partner
from base.models import Company, User, CompanyRelatedModel, NamedModel
from products.models import Product, UoM

"""
models.py

Modèles Django pour une solution SaaS de gestion de pharmacie :
- Catalogue produits pharmaceutiques
- Gestion des stocks et traçabilité
- Facturation, achats, partenaires (patients, fournisseurs, médecins)
- Adapté au multi-tenant (multi-pharmacies)
- Optimisé pour le contexte cloud (UUID)
"""

# =========================
# PURCHASE / ACHATS
# =========================

class PurchaseOrder(models.Model):
    """
    Commande d'achat de médicaments.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=128)
    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name='purchase_orders')
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='purchase_orders')
    date_order = models.DateTimeField()
    state = models.CharField(max_length=32)
    origin = models.CharField(max_length=128, blank=True, null=True)
    amount_total = models.DecimalField(max_digits=12, decimal_places=2)
    expected_receipt_date = models.DateField(blank=True, null=True)
    supplier_reference = models.CharField(max_length=128, blank=True, null=True)
    expected_delivery_date = models.DateField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchase_order"
        verbose_name = "Commande achat"

class PurchaseOrderLine(models.Model):
    """
    Ligne de commande d'achat.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='purchase_order_lines')
    product_qty = models.DecimalField(max_digits=12, decimal_places=2)
    product_uom = models.ForeignKey(UoM, on_delete=models.CASCADE, related_name='purchase_order_lines')
    price_unit = models.DecimalField(max_digits=12, decimal_places=2)
    date_planned = models.DateField(blank=True, null=True)
    batch_number = models.CharField(max_length=64, blank=True, null=True)
    expiration_date = models.DateField(blank=True, null=True)
    cold_chain_required = models.BooleanField(default=False)
    supplier_note = models.TextField(blank=True, null=True)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='purchase_order_lines')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "purchase_order_line"
        verbose_name = "Ligne commande achat"
