import uuid
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError

from partner.models import Partner
from base.models import (
    Company, User, CompanyRelatedModel, NamedModel, 
    TrackingMixin, AuditMixin, PharmacySpecificMixin
)
from products.models import Product
from stock.models import ProductionLot

"""
models.py - Modèles comptables et de facturation

Modèles Django pour la gestion comptable d'une solution SaaS pharmaceutique :
- Factures et avoirs (patients/fournisseurs)
- Journaux comptables multi-devises
- Taxes spécialisées pharmacie
- Intégration assurance santé
- Traçabilité des prescriptions
- Adapté au multi-tenant avec audit complet
"""

# =========================
# MANAGERS SPÉCIALISÉS COMPTABILITÉ
# =========================

class AccountMoveQuerySet(models.QuerySet):
    """
    QuerySet spécialisé pour les mouvements comptables.
    """
    def invoices(self):
        """Filtre les factures (out_invoice, in_invoice)"""
        return self.filter(move_type__in=['out_invoice', 'in_invoice'])
    
    def refunds(self):
        """Filtre les avoirs (out_refund, in_refund)"""
        return self.filter(move_type__in=['out_refund', 'in_refund'])
    
    def customer_invoices(self):
        """Filtre les factures clients"""
        return self.filter(move_type='out_invoice')
    
    def supplier_invoices(self):
        """Filtre les factures fournisseurs"""
        return self.filter(move_type='in_invoice')
    
    def prescription_related(self):
        """Filtre les mouvements liés à des prescriptions"""
        return self.exclude(prescription_ref__isnull=True).exclude(prescription_ref='')
    
    def insurance_covered(self):
        """Filtre les mouvements avec couverture assurance"""
        return self.exclude(insurance_coverage__isnull=True)
    
    def pending(self):
        """Filtre les mouvements en attente"""
        return self.filter(state='draft')
    
    def validated(self):
        """Filtre les mouvements validés"""
        return self.filter(state='posted')

class AccountMoveManager(models.Manager):
    """
    Manager spécialisé pour les mouvements comptables.
    """
    def get_queryset(self):
        return AccountMoveQuerySet(self.model, using=self._db)
    
    def invoices(self):
        return self.get_queryset().invoices()
    
    def customer_invoices(self):
        return self.get_queryset().customer_invoices()
    
    def supplier_invoices(self):
        return self.get_queryset().supplier_invoices()
    
    def prescription_related(self):
        return self.get_queryset().prescription_related()

# =========================
# ACCOUNTING / INVOICING MODELS
# =========================

class AccountMove(CompanyRelatedModel, TrackingMixin, AuditMixin, PharmacySpecificMixin):
    """
    Mouvement comptable (facture, avoir, etc.) avec tracking complet.
    
    Représente toutes les transactions financières de la pharmacie :
    - Factures clients (vente de médicaments)
    - Factures fournisseurs (achats)
    - Avoirs et remboursements
    - Intégration avec systèmes d'assurance
    """
    
    name = models.CharField(
        max_length=128,
        help_text="Numéro de facture/avoir généré automatiquement"
    )
    date = models.DateField(
        help_text="Date de la facture"
    )
    ref = models.CharField(
        max_length=128, 
        blank=True, 
        null=True,
        help_text="Référence externe (numéro fournisseur, etc.)"
    )
    partner = models.ForeignKey(
        Partner, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='account_moves',
        help_text="Client ou fournisseur"
    )
    journal = models.ForeignKey(
        'AccountJournal', 
        on_delete=models.CASCADE, 
        related_name='moves',
        help_text="Journal comptable utilisé"
    )
    move_type = models.CharField(
        max_length=32, 
        choices=[
            ('out_invoice', 'Facture client'),
            ('in_invoice', 'Facture fournisseur'),
            ('out_refund', 'Avoir client'),
            ('in_refund', 'Avoir fournisseur')
        ],
        help_text="Type de mouvement comptable"
    )
    amount_total = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        help_text="Montant total TTC"
    )
    amount_untaxed = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        default=0,
        help_text="Montant hors taxes"
    )
    amount_tax = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        default=0,
        help_text="Montant des taxes"
    )
    state = models.CharField(
        max_length=32,
        choices=[
            ('draft', 'Brouillon'),
            ('posted', 'Validé'),
            ('cancelled', 'Annulé')
        ],
        default='draft',
        help_text="État de la facture"
    )
    
    # Champs spécifiques pharmacie
    pharmacy_branch = models.ForeignKey(
        Company, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='branch_account_moves',
        help_text="Succursale pharmacie (si multi-branches)"
    )
    drug_batch = models.ForeignKey(
        ProductionLot, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='account_moves',
        help_text="Lot de médicament associé"
    )
    prescription_ref = models.CharField(
        max_length=128, 
        blank=True, 
        null=True,
        help_text="Référence de la prescription médicale"
    )
    prescribing_doctor = models.ForeignKey(
        Partner,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prescribed_moves',
        limit_choices_to={'is_doctor': True},
        help_text="Médecin prescripteur"
    )
    insurance_coverage = models.DecimalField(
        max_digits=5, 
        decimal_places=2, 
        blank=True, 
        null=True, 
        help_text="Pourcentage de couverture assurance (0-100)"
    )
    insurance_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Montant pris en charge par l'assurance"
    )
    patient_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Montant à la charge du patient"
    )
    payment_method = models.CharField(
        max_length=32, 
        choices=[
            ('cash', 'Espèces'),
            ('card', 'Carte bancaire'),
            ('insurance', 'Assurance'),
            ('mixed', 'Mixte'),
            ('credit', 'Crédit')
        ], 
        blank=True, 
        null=True,
        help_text="Mode de paiement"
    )
    
    # Manager personnalisé
    objects = AccountMoveManager()

    class Meta:
        db_table = "account_move"
        verbose_name = "Mouvement comptable"
        verbose_name_plural = "Mouvements comptables"
        indexes = [
            models.Index(fields=['move_type', 'state']),
            models.Index(fields=['date']),
            models.Index(fields=['prescription_ref']),
        ]

    def __str__(self):
        return f"{self.name} - {self.partner} - {self.amount_total}€"
    
    def clean(self):
        """
        Validation spécialisée pour les mouvements pharmaceutiques.
        """
        super().clean()
        
        # Validation assurance
        if self.insurance_coverage and (self.insurance_coverage < 0 or self.insurance_coverage > 100):
            raise ValidationError("La couverture assurance doit être entre 0 et 100%")
        
        # Validation cohérence montants
        if self.insurance_amount + self.patient_amount != self.amount_total:
            # Recalculer automatiquement si possible
            if self.insurance_coverage and self.amount_total:
                self.insurance_amount = self.amount_total * (self.insurance_coverage / 100)
                self.patient_amount = self.amount_total - self.insurance_amount
    
    def calculate_insurance_split(self):
        """
        Calcule la répartition assurance/patient.
        """
        if self.insurance_coverage and self.amount_total:
            self.insurance_amount = self.amount_total * (self.insurance_coverage / 100)
            self.patient_amount = self.amount_total - self.insurance_amount
            self.save()
    
    def is_prescription_required(self):
        """
        Vérifie si cette facture nécessite une prescription.
        """
        for line in self.lines.all():
            if line.product and hasattr(line.product, 'requires_prescription'):
                if line.product.requires_prescription:
                    return True
        return False
    
    def validate_prescription_compliance(self):
        """
        Valide la conformité avec les exigences de prescription.
        """
        if self.is_prescription_required() and not self.prescription_ref:
            raise ValidationError("Une prescription est requise pour cette facture")

class AccountMoveLine(CompanyRelatedModel, TrackingMixin, AuditMixin):
    """
    Ligne de mouvement comptable avec détails produit et traçabilité.
    
    Représente chaque ligne d'une facture avec :
    - Détails du produit pharmaceutique
    - Quantités et prix
    - Taxes applicables
    - Informations de traçabilité (lot, expiration)
    """
    
    move = models.ForeignKey(
        AccountMove, 
        on_delete=models.CASCADE, 
        related_name='lines',
        help_text="Facture parent"
    )
    account = models.ForeignKey(
        'AccountAccount', 
        on_delete=models.CASCADE, 
        related_name='move_lines',
        help_text="Compte comptable"
    )
    product = models.ForeignKey(
        Product, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='account_move_lines',
        help_text="Produit pharmaceutique"
    )
    name = models.CharField(
        max_length=256,
        help_text="Description de la ligne"
    )
    quantity = models.DecimalField(
        max_digits=12, 
        decimal_places=3,
        default=1,
        help_text="Quantité vendue/achetée"
    )
    price_unit = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        help_text="Prix unitaire"
    )
    price_subtotal = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        help_text="Sous-total HT"
    )
    price_total = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        help_text="Total TTC"
    )
    debit = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        default=0,
        help_text="Montant au débit"
    )
    credit = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        default=0,
        help_text="Montant au crédit"
    )
    balance = models.DecimalField(
        max_digits=12, 
        decimal_places=2,
        default=0,
        help_text="Solde de la ligne"
    )
    tax_ids = models.ManyToManyField(
        'AccountTax', 
        blank=True, 
        related_name='move_lines',
        help_text="Taxes applicables"
    )
    
    # Informations pharmaceutiques spécifiques
    lot_number = models.CharField(
        max_length=64, 
        blank=True, 
        null=True,
        help_text="Numéro de lot du produit vendu"
    )
    expiration_date = models.DateField(
        blank=True, 
        null=True,
        help_text="Date d'expiration du lot"
    )
    cold_chain = models.BooleanField(
        default=False,
        help_text="Produit nécessitant la chaîne du froid"
    )
    controlled_substance = models.BooleanField(
        default=False,
        help_text="Substance contrôlée nécessitant traçabilité renforcée"
    )
    dispensed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='dispensed_lines',
        help_text="Pharmacien ayant dispensé le produit"
    )

    class Meta:
        db_table = "account_move_line"
        verbose_name = "Ligne mouvement comptable"
        verbose_name_plural = "Lignes mouvements comptables"
        indexes = [
            models.Index(fields=['product']),
            models.Index(fields=['lot_number']),
        ]

    def __str__(self):
        return f"{self.move.name} - {self.name}"
    
    def clean(self):
        """
        Validation des lignes de facture pharmaceutiques.
        """
        super().clean()
        
        # Validation substance contrôlée
        if self.controlled_substance and not self.dispensed_by:
            raise ValidationError("Un pharmacien doit être assigné pour les substances contrôlées")
        
        if self.controlled_substance and self.dispensed_by:
            if not self.dispensed_by.is_pharmacist():
                raise ValidationError("Seul un pharmacien peut dispenser des substances contrôlées")
        
        # Validation cohérence prix
        calculated_subtotal = self.quantity * self.price_unit
        if abs(self.price_subtotal - calculated_subtotal) > 0.01:
            self.price_subtotal = calculated_subtotal

class AccountJournal(NamedModel, TrackingMixin):
    """
    Journal comptable avec spécialisations pharmaceutiques.
    
    Organise les écritures comptables par type :
    - Ventes pharmacie
    - Achats médicaments
    - Trésorerie
    - Opérations diverses
    """
    
    code = models.CharField(
        max_length=16,
        help_text="Code court du journal"
    )
    type = models.CharField(
        max_length=32,
        choices=[
            ('sale', 'Ventes'),
            ('purchase', 'Achats'), 
            ('cash', 'Caisse'),
            ('bank', 'Banque'),
            ('general', 'Opérations diverses')
        ],
        help_text="Type de journal"
    )
    currency = models.CharField(
        max_length=8,
        default='EUR',
        help_text="Devise du journal"
    )
    sequence_prefix = models.CharField(
        max_length=16,
        blank=True,
        help_text="Préfixe pour la numérotation automatique"
    )
    active = models.BooleanField(
        default=True,
        help_text="Journal actif"
    )
    
    # Spécialisations pharmacie
    pharmacy_specific = models.BooleanField(
        default=False,
        help_text="Journal spécialisé pour opérations pharmaceutiques"
    )
    requires_prescription_check = models.BooleanField(
        default=False,
        help_text="Vérification automatique des prescriptions"
    )

    class Meta:
        db_table = "account_journal"
        verbose_name = "Journal comptable"
        verbose_name_plural = "Journaux comptables"
        unique_together = ['code', 'company']

    def __str__(self):
        return f"{self.code} - {self.name}"

class AccountAccount(NamedModel, TrackingMixin):
    """
    Compte comptable avec plan comptable pharmaceutique.
    
    Représente les comptes du plan comptable adaptés
    aux spécificités de l'activité pharmaceutique.
    """
    
    code = models.CharField(
        max_length=32,
        help_text="Code comptable (ex: 701.001)"
    )
    account_type = models.ForeignKey(
        'AccountAccountType', 
        on_delete=models.CASCADE, 
        related_name='accounts',
        help_text="Type de compte"
    )
    reconcile = models.BooleanField(
        default=False,
        help_text="Compte lettrable"
    )
    active = models.BooleanField(
        default=True,
        help_text="Compte actif"
    )
    
    # Spécialisations pharmacie  
    pharmaceutical_category = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        choices=[
            ('prescription_drugs', 'Médicaments sur prescription'),
            ('otc_drugs', 'Médicaments en libre-service'),
            ('medical_devices', 'Dispositifs médicaux'),
            ('cosmetics', 'Cosmétiques'),
            ('insurance_refunds', 'Remboursements assurance')
        ],
        help_text="Catégorie pharmaceutique"
    )

    class Meta:
        db_table = "account_account"
        verbose_name = "Compte comptable"
        verbose_name_plural = "Comptes comptables"
        unique_together = ['code', 'company']

    def __str__(self):
        return f"{self.code} - {self.name}"

class AccountAccountType(NamedModel):
    """
    Type de compte comptable.
    
    Définit les catégories de comptes selon le plan
    comptable français adapté aux pharmacies.
    """
    
    code = models.CharField(
        max_length=16,
        help_text="Code du type de compte"
    )
    include_initial_balance = models.BooleanField(
        default=True,
        help_text="Inclure dans le bilan d'ouverture"
    )
    
    class Meta:
        db_table = "account_account_type"
        verbose_name = "Type compte comptable"
        verbose_name_plural = "Types comptes comptables"
        unique_together = ['code', 'company']

class AccountTax(NamedModel, TrackingMixin, PharmacySpecificMixin):
    """
    Taxe applicable avec spécificités pharmaceutiques.
    
    Gère les différents taux de TVA selon le type de produit :
    - Médicaments remboursables (taux réduit)
    - Médicaments non remboursables
    - Dispositifs médicaux
    - Cosmétiques et parapharmacie
    """
    
    amount = models.DecimalField(
        max_digits=6, 
        decimal_places=2,
        help_text="Taux de taxe (ex: 20.00 pour 20%)"
    )
    type_tax_use = models.CharField(
        max_length=16, 
        choices=[
            ('sale', 'Vente'), 
            ('purchase', 'Achat')
        ],
        help_text="Type d'utilisation de la taxe"
    )
    tax_group = models.ForeignKey(
        'AccountTaxGroup', 
        on_delete=models.CASCADE, 
        related_name='taxes',
        help_text="Groupe de taxes"
    )
    active = models.BooleanField(
        default=True,
        help_text="Taxe active"
    )
    
    # Spécificités pharmaceutiques
    is_pharma_exempt = models.BooleanField(
        default=False,
        help_text="Exemption pharmaceutique"
    )
    pharmaceutical_rate_type = models.CharField(
        max_length=32,
        choices=[
            ('standard', 'Taux normal'),
            ('reduced_reimbursable', 'Taux réduit médicaments remboursables'),
            ('super_reduced', 'Taux super réduit'),
            ('exempt', 'Exonéré')
        ],
        default='standard',
        help_text="Type de taux pharmaceutique"
    )
    applies_to_controlled = models.BooleanField(
        default=True,
        help_text="S'applique aux substances contrôlées"
    )

    class Meta:
        db_table = "account_tax"
        verbose_name = "Taxe"
        verbose_name_plural = "Taxes"
        unique_together = ['name', 'company']

    def __str__(self):
        return f"{self.name} ({self.amount}%)"

class AccountTaxGroup(NamedModel):
    """
    Groupe de taxes pour organisation et rapports.
    
    Permet de regrouper les taxes par catégorie
    pour faciliter les déclarations fiscales.
    """
    
    sequence = models.IntegerField(
        default=10,
        help_text="Ordre d'affichage"
    )
    
    class Meta:
        db_table = "account_tax_group"
        verbose_name = "Groupe taxe"
        verbose_name_plural = "Groupes taxes"
        ordering = ['sequence', 'name']
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='account_moves')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_move"
        verbose_name = "Mouvement comptable"

class AccountMoveLine(models.Model):
    """
    Ligne de mouvement comptable (détail produit, taxe...).
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    move = models.ForeignKey(AccountMove, on_delete=models.CASCADE, related_name='lines')
    account = models.ForeignKey('AccountAccount', on_delete=models.CASCADE, related_name='move_lines')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='account_move_lines')
    debit = models.DecimalField(max_digits=12, decimal_places=2)
    credit = models.DecimalField(max_digits=12, decimal_places=2)
    balance = models.DecimalField(max_digits=12, decimal_places=2)
    tax_ids = models.ManyToManyField('AccountTax', blank=True, related_name='move_lines')
    expiration_date = models.DateField(blank=True, null=True)
    cold_chain = models.BooleanField(default=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='account_move_lines')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_move_line"
        verbose_name = "Ligne mouvement comptable"

class AccountJournal(models.Model):
    """
    Journal comptable.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=64)
    type = models.CharField(max_length=32)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='journals')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_journal"
        verbose_name = "Journal comptable"

class AccountAccount(models.Model):
    """
    Compte comptable.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=128)
    code = models.CharField(max_length=32)
    account_type = models.ForeignKey('AccountAccountType', on_delete=models.CASCADE, related_name='accounts')
    reconcile = models.BooleanField(default=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='accounts')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_account"
        verbose_name = "Compte comptable"

class AccountAccountType(models.Model):
    """
    Type de compte comptable.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=64)
    code = models.CharField(max_length=16)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='account_types')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_account_type"
        verbose_name = "Type compte comptable"

class AccountTax(models.Model):
    """
    Taxe applicable.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=64)
    amount = models.DecimalField(max_digits=6, decimal_places=2)
    type_tax_use = models.CharField(max_length=16, choices=[('sale', 'Vente'), ('purchase', 'Achat')])
    tax_group = models.ForeignKey('AccountTaxGroup', on_delete=models.CASCADE, related_name='taxes')
    is_pharma_exempt = models.BooleanField(default=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='taxes')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_tax"
        verbose_name = "Taxe"

class AccountTaxGroup(models.Model):
    """
    Groupe de taxes.
    """
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    name = models.CharField(max_length=64)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name='tax_groups')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "account_tax_group"
        verbose_name = "Groupe taxe"
