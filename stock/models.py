from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError

from base.models import (
    Company,
    User,
    BaseModel,
    NamedModel,
    TrackingMixin,
    AuditMixin,
    PharmacySpecificMixin,
)
from pharmacy_saas.partner.models import Partner
from products.models import Product, UoM

"""
models.py - Modèles de gestion des stocks pharmaceutiques

Modèles Django pour la gestion complète des stocks d'une pharmacie :
- Entrepôts et emplacements avec conditions de stockage
- Traçabilité complète par lots et numéros de série
- Mouvements de stock avec audit trail
- Gestion des seuils et alertes automatiques
- Inventaires et rapprochements
- Conformité aux exigences réglementaires pharmaceutiques
- Support des chaînes du froid et substances contrôlées
"""

# =========================
# MANAGERS SPÉCIALISÉS STOCK
# =========================


class StockMoveQuerySet(models.QuerySet):
    """
    QuerySet spécialisé pour les mouvements de stock.
    """

    def incoming(self):
        """Filtre les mouvements d'entrée"""
        return self.filter(
            location_dest__usage="internal", location__usage__in=["supplier", "transit"]
        )

    def outgoing(self):
        """Filtre les mouvements de sortie"""
        return self.filter(
            location__usage="internal", location_dest__usage__in=["customer", "transit"]
        )

    def internal(self):
        """Filtre les mouvements internes"""
        return self.filter(location__usage="internal", location_dest__usage="internal")

    def by_product(self, product):
        """Filtre par produit"""
        return self.filter(product=product)

    def expired_products(self):
        """Filtre les mouvements de produits expirés"""
        return self.filter(lot__expiration_date__lte=timezone.now().date())

    def controlled_substances(self):
        """Filtre les mouvements de substances contrôlées"""
        return self.filter(product__controlled_substance=True)

    def cold_chain_required(self):
        """Filtre les produits nécessitant la chaîne du froid"""
        return self.filter(location__storage_condition__in=["froid", "congelation"])

    def pending_validation(self):
        """Filtre les mouvements en attente de validation"""
        return self.filter(state="assigned")

    def validated(self):
        """Filtre les mouvements validés"""
        return self.filter(state="done")


class StockMoveManager(models.Manager):
    """
    Manager spécialisé pour les mouvements de stock.
    """

    def get_queryset(self):
        return StockMoveQuerySet(self.model, using=self._db)

    def incoming(self):
        return self.get_queryset().incoming()

    def outgoing(self):
        return self.get_queryset().outgoing()

    def controlled_substances(self):
        return self.get_queryset().controlled_substances()


class StockQuantQuerySet(models.QuerySet):
    """
    QuerySet pour les quantités en stock.
    """

    def available(self):
        """Stock disponible (quantité > 0)"""
        return self.filter(quantity__gt=0)

    def by_location(self, location):
        """Filtre par emplacement"""
        return self.filter(location=location)

    def expired(self):
        """Stock expiré"""
        return self.filter(lot__expiration_date__lte=timezone.now().date())

    def expiring_soon(self, days=30):
        """Stock expirant bientôt"""
        cutoff_date = timezone.now().date() + timezone.timedelta(days=days)
        return self.filter(
            lot__expiration_date__lte=cutoff_date,
            lot__expiration_date__gt=timezone.now().date(),
        )

    def low_stock(self):
        """Stock en dessous du seuil minimum"""
        # Nécessite une jointure avec les règles de stock
        return self.filter(quantity__lt=models.F("product__minimum_qty"))


class StockQuantManager(models.Manager):
    """
    Manager pour les quantités en stock.
    """

    def get_queryset(self):
        return StockQuantQuerySet(self.model, using=self._db)

    def available(self):
        return self.get_queryset().available()

    def expired(self):
        return self.get_queryset().expired()

    def expiring_soon(self, days=30):
        return self.get_queryset().expiring_soon(days)


# =========================
# STOCK / INVENTORY MODELS
# =========================


class Warehouse(NamedModel, TrackingMixin, PharmacySpecificMixin):
    """
    Entrepôt de stockage avec spécialisations pharmaceutiques.

    Représente un entrepôt ou une zone de stockage avec :
    - Conditions de stockage spécialisées
    - Capacités de stockage réfrigéré
    - Contrôles d'accès pour substances contrôlées
    - Certification et conformité réglementaire
    - Relation claire avec l'entreprise propriétaire/gestionnaire
    """

    code = models.CharField(max_length=16, help_text="Code court de l'entrepôt")
    owner_partner = models.ForeignKey(
        Partner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="owned_packages",
    )
    address = models.TextField(
        blank=True, null=True, help_text="Adresse physique de l'entrepôt"
    )

    # Relation avec Company (propriétaire/gestionnaire)
    owner = models.ForeignKey(
        Company,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="owned_warehouses",
        help_text="Entreprise propriétaire/gestionnaire de l'entrepôt",
    )

    # Spécialisations pharmaceutiques
    cold_chain_capacity = models.IntegerField(
        blank=True, null=True, help_text="Capacité de stockage réfrigéré en litres"
    )
    freezer_capacity = models.IntegerField(
        blank=True, null=True, help_text="Capacité de congélation en litres"
    )
    controlled_access = models.BooleanField(
        default=False, help_text="Accès contrôlé pour substances réglementées"
    )
    security_level = models.CharField(
        max_length=32,
        choices=[("standard", "Standard"), ("high", "Élevé"), ("maximum", "Maximum")],
        default="standard",
        help_text="Niveau de sécurité requis",
    )
    temperature_monitoring = models.BooleanField(
        default=False, help_text="Surveillance automatique de la température"
    )
    active = models.BooleanField(default=True, help_text="Entrepôt actif")

    class Meta:
        db_table = "stock_warehouse"
        verbose_name = "Entrepôt"
        verbose_name_plural = "Entrepôts"
        unique_together = ["code", "name"]

    def __str__(self):
        return f"{self.code} - {self.name}"

    def get_total_capacity(self):
        """Calcule la capacité totale de stockage."""
        total = 0
        if self.cold_chain_capacity:
            total += self.cold_chain_capacity
        if self.freezer_capacity:
            total += self.freezer_capacity
        return total

    def requires_special_handling(self):
        """Vérifie si l'entrepôt nécessite une gestion spéciale."""
        return self.controlled_access or self.security_level != "standard"

    def get_owner_info(self):
        """Retourne les informations du propriétaire."""
        if self.owner:
            return {
                "name": self.owner.name,
                "type": self.owner.company_type,
                "license": self.owner.supplier_license,
            }
        return None


class Location(NamedModel, TrackingMixin, PharmacySpecificMixin):
    """
    Emplacement de stockage avec conditions spécialisées.

    Représente un emplacement spécifique dans un entrepôt :
    - Étagères, réfrigérateurs, coffres-forts
    - Conditions de stockage spécifiques
    - Restrictions d'accès par type de produit
    - Traçabilité des mouvements
    """

    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name="locations",
        help_text="Entrepôt parent",
    )
    usage = models.CharField(
        max_length=32,
        choices=[
            ("internal", "Interne"),
            ("supplier", "Fournisseur"),
            ("customer", "Client"),
            ("inventory", "Inventaire"),
            ("production", "Production"),
            ("transit", "Transit"),
            ("quarantine", "Quarantaine"),
            ("return", "Retour"),
        ],
        help_text="Type d'utilisation de l'emplacement",
    )  # cree une table
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
        help_text="Emplacement parent (hiérarchie)",
    )
    storage_condition = models.CharField(
        max_length=32,
        choices=[
            ("ambient", "Ambiant (15-25°C)"),
            ("cool", "Frais (8-15°C)"),
            ("cold", "Froid (2-8°C)"),
            ("frozen", "Congelé (-18°C)"),
            ("controlled", "Température contrôlée"),
            ("dry", "Sec"),
            ("dark", "À l'abri de la lumière"),
        ],
        default="ambient",
        help_text="Conditions de stockage requises",
    )  # cree une table
    restricted_access = models.BooleanField(
        default=False, help_text="Accès restreint (substances contrôlées)"
    )
    max_capacity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Capacité maximum en unités",
    )
    current_capacity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Capacité actuelle utilisée",
    )
    active = models.BooleanField(default=True, help_text="Emplacement actif")

    # Contrôles spécialisés
    authorized_users = models.ManyToManyField(
        User,
        blank=True,
        related_name="authorized_locations",
        help_text="Utilisateurs autorisés (si accès restreint)",
    )
    requires_pharmacist = models.BooleanField(
        default=False, help_text="Nécessite la présence d'un pharmacien"
    )

    class Meta:
        db_table = "stock_location"
        verbose_name = "Emplacement"
        verbose_name_plural = "Emplacements"
        unique_together = ["name", "warehouse"]

    def __str__(self):
        return f"{self.warehouse.code} - {self.name}"

    def clean(self):
        """Validation des emplacements."""
        super().clean()

        # Vérifier la cohérence des capacités
        if self.max_capacity and self.current_capacity > self.max_capacity:
            raise ValidationError(
                "La capacité actuelle ne peut pas dépasser la capacité maximum"
            )

    def is_available_for_product(self, product, user=None):
        """
        Vérifie si l'emplacement est disponible pour un produit donné.
        """
        # Vérifier l'accès restreint
        if self.restricted_access:
            if not user or user not in self.authorized_users.all():
                return False

        # Vérifier la nécessité d'un pharmacien
        if self.requires_pharmacist:
            if not user or not user.is_pharmacist():
                return False

        # Vérifier les conditions de stockage
        if hasattr(product, "default_storage_conditions"):
            required_condition = getattr(
                product, "default_storage_conditions", "ambient"
            )
            if required_condition and required_condition != self.storage_condition:
                return False

        return True

    def get_available_capacity(self):
        """Calcule la capacité disponible."""
        if self.max_capacity:
            return self.max_capacity - self.current_capacity
        return None


class ProductionLot(BaseModel, TrackingMixin, AuditMixin, PharmacySpecificMixin):
    """
    Lot de production pour traçabilité pharmaceutique complète.

    Représente un lot ou numéro de série avec :
    - Traçabilité complète fabricant → patient
    - Dates de fabrication et expiration
    - Statuts de rappel et alerte
    - Historique des mouvements
    - Conformité réglementaire
    """

    name = models.CharField(max_length=64, help_text="Numéro de lot unique")
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="lots",
        help_text="Produit associé",
    )
    supplier = models.ForeignKey(
        Company,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="production_lots",
        help_text="Fournisseur/Fabricant du lot",
    )

    # Dates de traçabilité
    manufacturing_date = models.DateField(
        blank=True, null=True, help_text="Date de fabrication"
    )
    expiration_date = models.DateField(
        blank=True, null=True, help_text="Date d'expiration"
    )
    received_date = models.DateField(
        blank=True, null=True, help_text="Date de réception en pharmacie"
    )

    # Informations fournisseur
    supplier_lot_ref = models.CharField(
        max_length=64, blank=True, null=True, help_text="Référence lot fournisseur"
    )
    supplier_name = models.CharField(
        max_length=128, blank=True, null=True, help_text="Nom du fournisseur/fabricant"
    )

    # Statuts et alertes
    recall_flag = models.BooleanField(
        default=False, help_text="Lot rappelé par le fabricant"
    )
    recall_reason = models.TextField(
        blank=True, null=True, help_text="Raison du rappel"
    )
    quarantine_status = models.BooleanField(
        default=False, help_text="Lot en quarantaine"
    )
    quality_control_passed = models.BooleanField(
        default=True, help_text="Contrôle qualité passé"
    )

    # Informations réglementaires
    batch_certificate = models.TextField(
        blank=True, null=True, help_text="Certificat de lot/analyse"
    )
    regulatory_approval = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        help_text="Numéro d'autorisation réglementaire",
    )

    class Meta:
        db_table = "stock_production_lot"
        verbose_name = "Lot de production"
        verbose_name_plural = "Lots de production"
        unique_together = ["name", "product", "supplier"]
        indexes = [
            models.Index(fields=["expiration_date"]),
            models.Index(fields=["recall_flag"]),
        ]

    def __str__(self):
        return f"{self.name} - {self.product.name if hasattr(self.product, 'name') else self.product}"

    def clean(self):
        """Validation des lots."""
        super().clean()

        # Validation des dates
        if self.manufacturing_date and self.expiration_date:
            if self.manufacturing_date >= self.expiration_date:
                raise ValidationError(
                    "La date de fabrication doit être antérieure à la date d'expiration"
                )

        if self.received_date and self.manufacturing_date:
            if self.received_date < self.manufacturing_date:
                raise ValidationError(
                    "La date de réception ne peut pas être antérieure à la fabrication"
                )

    def is_expired(self):
        """Vérifie si le lot est expiré."""
        if self.expiration_date:
            return self.expiration_date <= timezone.now().date()
        return False

    def days_until_expiration(self):
        """Calcule les jours avant expiration."""
        if self.expiration_date:
            delta = self.expiration_date - timezone.now().date()
            return delta.days
        return None

    def is_dispensable(self):
        """Vérifie si le lot peut être dispensé."""
        return (
            not self.recall_flag
            and not self.quarantine_status
            and self.quality_control_passed
            and not self.is_expired()
            and self.regulatory_status == "approved"
        )

    def set_recall(self, reason, user=None):
        """Marque le lot comme rappelé."""
        self.recall_flag = True
        self.recall_reason = reason
        self.add_audit_entry("LOT_RECALLED", user, f"Reason: {reason}")
        self.save()


class StockMove(BaseModel, TrackingMixin, AuditMixin):
    """
    Mouvement de stock avec traçabilité complète.

    Enregistre tous les mouvements de produits :
    - Réceptions fournisseurs
    - Ventes clients
    - Transferts internes
    - Ajustements d'inventaire
    - Destructions/péremptions
    """

    name = models.CharField(
        max_length=128, help_text="Référence du mouvement"
    )  # cree une table
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="stock_moves",
        help_text="Produit déplacé",
    )
    lot = models.ForeignKey(
        ProductionLot,
        on_delete=models.CASCADE,
        related_name="stock_moves",
        null=True,
        blank=True,
        help_text="Lot spécifique (si traçabilité par lot)",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
        related_name="stock_moves_from",
        help_text="Emplacement source",
    )
    location_dest = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
        related_name="stock_moves_to",
        help_text="Emplacement destination",
    )

    # Quantités et unités
    product_qty = models.DecimalField(
        max_digits=12, decimal_places=3, help_text="Quantité déplacée"
    )
    product_uom = models.ForeignKey(
        UoM, on_delete=models.CASCADE, help_text="Unité de mesure"
    )

    # Dates et statuts
    date = models.DateTimeField(
        default=timezone.now, help_text="Date/heure du mouvement"
    )
    date_expected = models.DateTimeField(
        blank=True, null=True, help_text="Date prévue du mouvement"
    )
    state = models.CharField(
        max_length=32,
        choices=[
            ("draft", "Brouillon"),
            ("waiting", "En attente"),
            ("confirmed", "Confirmé"),
            ("assigned", "Assigné"),
            ("done", "Terminé"),
            ("cancelled", "Annulé"),
        ],
        default="draft",
        help_text="État du mouvement",
    )

    # Informations de traçabilité
    origin = models.CharField(
        max_length=128,
        blank=True,
        null=True,
        help_text="Document source (commande, facture, etc.)",
    )
    picking_type = models.CharField(
        max_length=32,
        choices=[
            ("incoming", "Réception"),
            ("outgoing", "Livraison"),
            ("internal", "Transfert interne"),
            ("inventory", "Inventaire"),
            ("manufacturing", "Production"),
            ("return", "Retour"),
        ],
        help_text="Type de mouvement",
    )

    # Validations pharmaceutiques
    validated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="validated_moves",
        help_text="Utilisateur ayant validé le mouvement",
    )
    requires_pharmacist_validation = models.BooleanField(
        default=False, help_text="Nécessite validation pharmacien"
    )
    temperature_controlled = models.BooleanField(
        default=False, help_text="Transport à température contrôlée"
    )

    # Manager personnalisé
    objects = StockMoveManager()

    class Meta:
        db_table = "stock_move"
        verbose_name = "Mouvement de stock"
        verbose_name_plural = "Mouvements de stock"
        indexes = [
            models.Index(fields=["state", "date"]),
            models.Index(fields=["product"]),
            models.Index(fields=["lot"]),
        ]

    def __str__(self):
        return f"{self.name} - {self.product} ({self.product_qty})"

    def clean(self):
        """Validation des mouvements."""
        super().clean()

        # Validation pharmacien pour substances contrôlées
        if self.requires_pharmacist_validation and self.state == "done":
            if not self.validated_by or not self.validated_by.is_pharmacist():
                raise ValidationError("Un pharmacien doit valider ce mouvement")

        # Validation cohérence emplacements
        if self.location == self.location_dest:
            raise ValidationError(
                "L'emplacement source et destination ne peuvent pas être identiques"
            )

    def validate_move(self, user):
        """Valide le mouvement de stock."""
        if self.requires_pharmacist_validation and not user.is_pharmacist():
            raise ValidationError("Seul un pharmacien peut valider ce mouvement")

        self.validated_by = user
        self.state = "done"
        self.add_audit_entry("MOVE_VALIDATED", user)
        self.save()


class StockQuant(BaseModel, TrackingMixin):
    """
    Quantité en stock par emplacement et lot.

    Table de quantités effectives en stock avec :
    - Suivi en temps réel des quantités
    - Répartition par emplacement et lot
    - Calculs automatiques de disponibilité
    - Alertes de stock minimum
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="stock_quants",
        help_text="Produit en stock",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
        related_name="stock_quants",
        help_text="Emplacement de stockage",
    )
    lot = models.ForeignKey(
        ProductionLot,
        on_delete=models.CASCADE,
        related_name="stock_quants",
        null=True,
        blank=True,
        help_text="Lot spécifique",
    )
    quantity = models.DecimalField(
        max_digits=12, decimal_places=3, default=0, help_text="Quantité en stock"
    )
    reserved_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, default=0, help_text="Quantité réservée"
    )

    # Informations de coût
    in_date = models.DateTimeField(
        default=timezone.now, help_text="Date d'entrée en stock"
    )
    cost = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, help_text="Coût unitaire d'achat"
    )

    # Manager personnalisé
    objects = StockQuantManager()

    class Meta:
        db_table = "stock_quant"
        verbose_name = "Quantité en stock"
        verbose_name_plural = "Quantités en stock"
        unique_together = ["product", "location", "lot"]
        indexes = [
            models.Index(fields=["quantity"]),
            models.Index(fields=["in_date"]),
        ]

    def __str__(self):
        return f"{self.product} - {self.location} - {self.quantity}"

    @property
    def available_quantity(self):
        """Quantité disponible (non réservée)."""
        return self.quantity - self.reserved_quantity

    def reserve_quantity(self, qty):
        """Réserve une quantité."""
        if qty > self.available_quantity:
            raise ValidationError("Quantité insuffisante pour la réservation")
        self.reserved_quantity += qty
        self.save()

    def release_reservation(self, qty):
        """Libère une réservation."""
        if qty > self.reserved_quantity:
            raise ValidationError("Impossible de libérer plus que la quantité réservée")
        self.reserved_quantity -= qty
        self.save()


class InventoryAdjustment(BaseModel, TrackingMixin, AuditMixin):
    """
    Ajustement d'inventaire avec justification.

    Enregistre les corrections de stock avec :
    - Écarts d'inventaire
    - Pertes et destructions
    - Vols et détériorations
    - Corrections administratives
    """

    name = models.CharField(max_length=128, help_text="Référence de l'ajustement")
    date = models.DateField(default=timezone.now, help_text="Date de l'ajustement")
    reason = models.CharField(
        max_length=32,
        choices=[
            ("inventory", "Écart d'inventaire"),
            ("loss", "Perte"),
            ("damage", "Détérioration"),
            ("theft", "Vol"),
            ("expiry", "Péremption"),
            ("return", "Retour fournisseur"),
            ("error", "Erreur administrative"),
        ],
        help_text="Raison de l'ajustement",
    )
    description = models.TextField(
        blank=True, null=True, help_text="Description détaillée"
    )
    state = models.CharField(
        max_length=32,
        choices=[("draft", "Brouillon"), ("confirmed", "Confirmé"), ("done", "Validé")],
        default="draft",
        help_text="État de l'ajustement",
    )
    approved_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_adjustments",
        help_text="Utilisateur ayant approuvé",
    )

    class Meta:
        db_table = "stock_inventory_adjustment"
        verbose_name = "Ajustement d'inventaire"
        verbose_name_plural = "Ajustements d'inventaire"


# =========================
# RELATION COMPANY/WAREHOUSE CLARIFIÉE
# =========================


class WarehouseOwnership(BaseModel):
    """
    Relation entre Company (fournisseur) et Warehouse (entrepôt).

    Définit qui possède/gère quel entrepôt :
    - Pharmacie propriétaire de ses entrepôts
    - Fournisseurs gérant leurs propres entrepôts
    - Partenariats logistiques (stockage chez tiers)
    """

    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name="ownerships",
        help_text="Entrepôt concerné",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="warehouse_ownerships",
        help_text="Entreprise propriétaire/gestionnaire",
    )
    ownership_type = models.CharField(
        max_length=32,
        choices=[
            ("owner", "Propriétaire"),
            ("manager", "Gestionnaire"),
            ("partner", "Partenaire logistique"),
            ("subcontractor", "Sous-traitant"),
        ],
        default="owner",
        help_text="Type de relation",
    )
    start_date = models.DateField(
        default=timezone.now, help_text="Date de début de la relation"
    )
    end_date = models.DateField(
        blank=True, null=True, help_text="Date de fin (si temporaire)"
    )
    is_active = models.BooleanField(default=True, help_text="Relation active")

    class Meta:
        db_table = "stock_warehouse_ownership"
        verbose_name = "Propriété d'entrepôt"
        verbose_name_plural = "Propriétés d'entrepôts"
        unique_together = ["warehouse", "company", "ownership_type"]

    def __str__(self):
        return f"{self.company.name} ({self.ownership_type}) → {self.warehouse.name}"
