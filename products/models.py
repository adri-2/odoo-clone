from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from base.models import Company, User, BaseModel, NamedModel

"""
models.py

Modèles Django pour une solution SaaS de gestion de pharmacie :
- Catalogue produits pharmaceutiques
- Gestion des stocks et traçabilité
- Facturation, achats, partenaires (patients, fournisseurs, médecins)
- Adapté au multi-tenant (multi-pharmacies)
- Optimisé pour le contexte cloud (UUID)
- Utilise l'héritage Django pour éviter la duplication de code
"""


# =========================
# PHARMACEUTICAL MIXINS
# =========================


class PharmaceuticalMixin(models.Model):
    """
    Mixin pour les propriétés pharmaceutiques communes.
    """

    lot_number = models.CharField(max_length=64, blank=True, null=True)
    expiration_date = models.DateField(blank=True, null=True)
    requires_prescription = models.BooleanField(default=False)
    is_generic = models.BooleanField(default=False)
    dosage_form = models.CharField(max_length=64, blank=True, null=True)
    strength = models.CharField(max_length=64, blank=True, null=True)

    class Meta:
        abstract = True

    def clean(self):
        """Validation des données pharmaceutiques."""
        super().clean()
        if self.expiration_date and self.expiration_date <= timezone.now().date():
            raise ValidationError(
                "La date d'expiration ne peut pas être dans le passé."
            )

        # Validation spécifique pour les substances contrôlées
        if hasattr(self, "controlled_substance") and self.controlled_substance:
            if not self.requires_prescription:
                raise ValidationError(
                    "Les substances contrôlées doivent nécessiter une prescription."
                )

    def is_expired(self):
        """Vérifie si le produit est expiré."""
        if self.expiration_date:
            return self.expiration_date <= timezone.now().date()
        return False

    def days_until_expiration(self):
        """Calcule le nombre de jours avant expiration."""
        if self.expiration_date:
            delta = self.expiration_date - timezone.now().date()
            return delta.days
        return None


class DrugInteractionMixin(models.Model):
    """
    Mixin pour la gestion des interactions médicamenteuses.
    """

    interaction_warnings = models.TextField(
        blank=True, null=True, help_text="Avertissements d'interactions"
    )
    contraindications = models.TextField(blank=True, null=True)
    side_effects = models.TextField(blank=True, null=True)

    class Meta:
        abstract = True


# =========================
# PRODUCT CATALOGUE
# =========================


class ProductCategory(NamedModel):
    """
    Catégorie de produit pharmaceutique.
    """

    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    category_risk_level = models.CharField(max_length=32, blank=True, null=True)

    class Meta:
        db_table = "product_category"
        verbose_name = "Catégorie produit"
        unique_together = ["name", "company"]


class Brand(NamedModel):
    """
    Marque de médicament.
    """

    country_origin = models.CharField(
        max_length=64, blank=True, null=True
    )  # cree une table
    is_generic = models.BooleanField(default=False)

    class Meta:
        db_table = "product_brand"
        verbose_name = "Marque"
        unique_together = ["name", "company"]


class UoMCategory(NamedModel):
    """
    Catégorie d'unité de mesure.
    """

    base_unit = models.ForeignKey(
        "UoM",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="base_for_categories",
    )

    class Meta:
        db_table = "product_uom_category"
        verbose_name = "Catégorie UoM"
        unique_together = ["name", "company"]


class UoM(NamedModel):
    """
    Unité de mesure.
    """

    category = models.ForeignKey(
        UoMCategory, on_delete=models.CASCADE, related_name="uoms"
    )
    factor = models.DecimalField(max_digits=12, decimal_places=6, default=1.0)
    rounding = models.DecimalField(max_digits=12, decimal_places=6, default=0.01)

    class Meta:
        db_table = "product_uom"
        verbose_name = "Unité de mesure"
        unique_together = ["name", "category"]


class ProductTemplate(BaseModel, PharmaceuticalMixin, DrugInteractionMixin):
    """
    Modèle de produit pharmaceutique (template générique).
    Inclut une référence optionnelle au fabricant principal.
    """

    name = models.CharField(max_length=128)
    default_code = models.CharField(max_length=64, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    list_price = models.DecimalField(max_digits=12, decimal_places=2)
    standard_price = models.DecimalField(max_digits=12, decimal_places=2)
    categ = models.ForeignKey(
        ProductCategory, on_delete=models.CASCADE, related_name="products"
    )
    uom = models.ForeignKey(
        UoM, on_delete=models.CASCADE, related_name="product_templates"
    )
    uom_po = models.ForeignKey(
        UoM, on_delete=models.CASCADE, related_name="product_templates_po"
    )

    # Référence au fabricant principal (optionnel)
    manufacturer = models.ForeignKey(
        Company,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="manufactured_products",
        help_text="Fabricant principal du produit",
    )
    brand = models.ForeignKey(
        Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="products"
    )
    sale_ok = models.BooleanField(default=True)
    purchase_ok = models.BooleanField(default=True)
    active = models.BooleanField(default=True)
    tracking = models.CharField(
        max_length=16,
        choices=[("none", "Aucun"), ("lots", "Lots"), ("serial", "Numéro de série")],
        default="none",
    )  # cree une table

    # Champs spécifiques aux produits pharmaceutiques
    pharmacy_drug_type = models.CharField(max_length=64, blank=True, null=True)
    controlled_substance = models.BooleanField(default=False)
    default_storage_conditions = models.CharField(max_length=32, blank=True, null=True)
    therapeutic_class = models.CharField(max_length=64, blank=True, null=True)

    class Meta:
        db_table = "product_template"
        verbose_name = "Modèle produit"

    def __str__(self):
        return self.name


class Product(BaseModel, PharmaceuticalMixin):
    """
    Variante de produit (ex : par lot, dosage, etc.).
    """

    product_tmpl = models.ForeignKey(
        ProductTemplate, on_delete=models.CASCADE, related_name="variants"
    )
    barcode = models.CharField(
        max_length=64, blank=True, null=True
    )  # cree une table avoir
    default_code = models.CharField(max_length=64, blank=True, null=True)
    attribute_value_ids = models.ManyToManyField(
        "ProductAttributeValue", blank=True, related_name="products"
    )
    active = models.BooleanField(default=True)
    track_lot = models.BooleanField(default=False)
    track_serial = models.BooleanField(default=False)
    lead_time_days = models.IntegerField(default=0)
    max_dispense_quantity = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )
    packaging_id = models.ForeignKey(
        "ProductPackaging",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="products",
    )

    class Meta:
        db_table = "product_product"
        verbose_name = "Produit"

    def __str__(self):
        return (
            f"{self.product_tmpl.name} ({self.lot_number or self.barcode or self.id})"
        )


# arevoir l'ajout des atribues
class ProductPackaging(BaseModel):
    """
    Conditionnement du produit.
    """

    name = models.CharField(max_length=64)

    class Meta:
        db_table = "product_packaging"
        verbose_name = "Conditionnement"

    def __str__(self):
        return self.name


class ProductAttribute(BaseModel):
    """
    Attribut de produit (ex : dosage, forme...).
    """

    name = models.CharField(max_length=64)
    display_type = models.CharField(max_length=32, blank=True, null=True)
    pharma_specific = models.BooleanField(default=False)

    class Meta:
        db_table = "product_attribute"
        verbose_name = "Attribut produit"

    def __str__(self):
        return self.name


class ProductAttributeValue(BaseModel):
    """
    Valeur d'attribut de produit (ex : 500mg, 1g...).
    """

    attribute = models.ForeignKey(
        ProductAttribute, on_delete=models.CASCADE, related_name="values"
    )
    name = models.CharField(max_length=64)
    unit = models.CharField(max_length=16, blank=True, null=True)  # cree une table
    controlled_dosage_flag = models.BooleanField(default=False)

    class Meta:
        db_table = "product_attribute_value"
        verbose_name = "Valeur attribut produit"

    def __str__(self):
        return f"{self.name} {self.unit or ''}"


#  a revoir si supprime ou pas
class ProductAttributeProductValue(BaseModel):
    """
    Lien entre produit et valeur d'attribut (variant).
    """

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="attribute_values_link"
    )
    attribute_value = models.ForeignKey(
        ProductAttributeValue, on_delete=models.CASCADE, related_name="product_links"
    )
    is_default_variant = models.BooleanField(default=False)

    class Meta:
        db_table = "product_attribute_product_value"
        verbose_name = "Lien produit/valeur attribut"


# a reanalyse
class PriceHistory(BaseModel):
    """
    Historique des prix d'un produit.
    """

    product_tmpl = models.ForeignKey(
        ProductTemplate, on_delete=models.CASCADE, related_name="price_histories"
    )
    price = models.DecimalField(max_digits=12, decimal_places=2)
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    reason_for_change = models.CharField(max_length=128, blank=True, null=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="price_histories",
    )

    class Meta:
        db_table = "product_price_history"
        verbose_name = "Historique prix produit"


class SupplierInfo(BaseModel):
    """
    Informations fournisseur pour un produit.
    """

    supplier = models.ForeignKey(
        Company, on_delete=models.CASCADE, related_name="supplier_infos"
    )
    product_tmpl = models.ForeignKey(
        ProductTemplate, on_delete=models.CASCADE, related_name="supplier_infos"
    )
    price = models.DecimalField(max_digits=12, decimal_places=2)
    min_qty = models.DecimalField(max_digits=12, decimal_places=2)
    delay = models.IntegerField(default=0)
    lead_time = models.IntegerField(default=0)
    preferred_supplier = models.BooleanField(default=False)
    cold_chain_required = models.BooleanField(default=False)
    expiration_margin_days = models.IntegerField(blank=True, null=True)
    batch_tracking = models.BooleanField(default=False)

    class Meta:
        db_table = "product_supplierinfo"
        verbose_name = "Info fournisseur produit"
