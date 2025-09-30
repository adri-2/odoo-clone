import uuid
from django.db import models
from django.utils import timezone
from django.db.models import Q

"""
models.py - Module de base avec héritage et mixins avancés

Ce module contient :
- Modèles de base abstraits pour l'héritage
- Mixins spécialisés pour fonctionnalités communes
- Managers personnalisés pour requêtes optimisées
- Classes de base pour l'audit et le tracking

ARCHITECTURE CLARIFIÉE :
- Company = Fournisseurs/Fabricants (pas multi-tenant)
- User = Utilisateurs de LA pharmacie 
- Les données appartiennent à une seule pharmacie
"""

# =========================
# MANAGERS PERSONNALISÉS
# =========================

class BaseQuerySet(models.QuerySet):
    """
    QuerySet de base avec méthodes communes utiles.
    """
    def active(self):
        """Filtre les enregistrements actifs"""
        return self.filter(active=True) if hasattr(self.model, 'active') else self
    
    def recent(self, days=30):
        """Filtre les enregistrements récents"""
        cutoff_date = timezone.now() - timezone.timedelta(days=days)
        return self.filter(created_at__gte=cutoff_date)

class BaseManager(models.Manager):
    """
    Manager de base personnalisé.
    """
    def get_queryset(self):
        return BaseQuerySet(self.model, using=self._db)
    
    def active(self):
        return self.get_queryset().active()
    
    def recent(self, days=30):
        return self.get_queryset().recent(days)

class NamedModelQuerySet(BaseQuerySet):
    """
    QuerySet pour les modèles nommés avec recherche optimisée.
    """
    def search_by_name(self, query):
        """Recherche par nom avec support des caractères spéciaux"""
        return self.filter(
            Q(name__icontains=query) | 
            Q(name__unaccent__icontains=query)
        )
    
    def alphabetical(self):
        """Tri alphabétique par nom"""
        return self.order_by('name')

class NamedModelManager(BaseManager):
    """
    Manager pour les modèles nommés.
    """
    def get_queryset(self):
        return NamedModelQuerySet(self.model, using=self._db)
    
    def search_by_name(self, query):
        return self.get_queryset().search_by_name(query)
    
    def alphabetical(self):
        return self.get_queryset().alphabetical()

# =========================
# MIXINS SPÉCIALISÉS
# =========================

class TrackingMixin(models.Model):
    """
    Mixin pour le tracking des modifications d'entités.
    Ajoute des champs pour suivre qui a modifié quoi et quand.
    """
    created_by = models.ForeignKey(
        'User', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='%(class)s_created',
        help_text="Utilisateur qui a créé cet enregistrement"
    )
    updated_by = models.ForeignKey(
        'User', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='%(class)s_updated',
        help_text="Utilisateur qui a modifié cet enregistrement"
    )
    
    class Meta:
        abstract = True
    
    def set_tracking_user(self, user, is_creation=False):
        """
        Définit l'utilisateur pour le tracking.
        Args:
            user: Instance User qui effectue l'action
            is_creation: True si c'est une création, False pour modification
        """
        if is_creation:
            self.created_by = user
        self.updated_by = user

class AuditMixin(models.Model):
    """
    Mixin pour l'audit avancé avec journalisation des actions.
    Enregistre les actions importantes pour conformité réglementaire.
    """
    is_deleted = models.BooleanField(
        default=False,
        help_text="Suppression logique - l'enregistrement n'est pas physiquement supprimé"
    )
    deleted_at = models.DateTimeField(
        null=True, 
        blank=True,
        help_text="Date et heure de suppression logique"
    )
    deleted_by = models.ForeignKey(
        'User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='%(class)s_deleted',
        help_text="Utilisateur qui a effectué la suppression logique"
    )
    audit_trail = models.TextField(
        blank=True,
        null=True,
        help_text="Historique des modifications pour audit"
    )
    
    class Meta:
        abstract = True
    
    def soft_delete(self, user=None):
        """
        Effectue une suppression logique au lieu d'une suppression physique.
        """
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by = user
        self.save()
    
    def restore(self):
        """
        Restaure un enregistrement supprimé logiquement.
        """
        self.is_deleted = False
        self.deleted_at = None
        self.deleted_by = None
        self.save()
    
    def add_audit_entry(self, action, user=None, details=None):
        """
        Ajoute une entrée au journal d'audit.
        """
        timestamp = timezone.now().isoformat()
        user_info = f"User: {user.name if user else 'System'}"
        entry = f"[{timestamp}] {action} - {user_info}"
        if details:
            entry += f" - {details}"
        
        if self.audit_trail:
            self.audit_trail += f"\n{entry}"
        else:
            self.audit_trail = entry
# a supprimer ou pas
class VersioningMixin(models.Model):
    """
    Mixin pour le versioning d'enregistrements.
    Utile pour les produits pharmaceutiques nécessitant un historique strict.
    """
    version_number = models.PositiveIntegerField(
        default=1,
        help_text="Numéro de version de cet enregistrement"
    )
    is_current_version = models.BooleanField(
        default=True,
        help_text="Indique si c'est la version actuelle"
    )
    parent_version = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='child_versions',
        help_text="Version parente de cet enregistrement"
    )
    
    class Meta:
        abstract = True
    
    def create_new_version(self, user=None):
        """
        Crée une nouvelle version de cet enregistrement.
        """
        # Marquer la version actuelle comme non-actuelle
        self.is_current_version = False
        self.save()
        
        # Créer la nouvelle version
        new_version = self.__class__.objects.get(pk=self.pk)
        new_version.pk = None  # Créer un nouvel objet
        new_version.version_number = self.version_number + 1
        new_version.is_current_version = True
        new_version.parent_version = self
        if hasattr(new_version, 'created_by') and user:
            new_version.created_by = user
        new_version.save()
        
        return new_version

# a supprimer ou pas
class PharmacySpecificMixin(models.Model):
    """
    Mixin pour les fonctionnalités spécifiques aux pharmacies.
    """
    regulatory_status = models.CharField(
        max_length=32,
        choices=[
            ('approved', 'Approuvé'),
            ('pending', 'En attente'),
            ('suspended', 'Suspendu'),
            ('rejected', 'Rejeté'),
        ],
        default='pending',
        help_text="Statut réglementaire"
    )
    compliance_notes = models.TextField(
        blank=True,
        null=True,
        help_text="Notes de conformité réglementaire"
    )
    last_inspection_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date de la dernière inspection"
    )
    
    class Meta:
        abstract = True
    
    def is_compliant(self):
        """Vérifie si l'entité est conforme aux réglementations."""
        return self.regulatory_status == 'approved'
    
    def needs_inspection(self, months_threshold=12):
        """Vérifie si une inspection est nécessaire."""
        if not self.last_inspection_date:
            return True
        
        threshold_date = timezone.now().date() - timezone.timedelta(days=months_threshold * 30)
        return self.last_inspection_date < threshold_date

# =========================
# BASE ABSTRACT MODELS FOR INHERITANCE
# =========================


class BaseModel(models.Model):
    """
    Modèle de base abstrait avec les champs communs essentiels.
    
    Fournit :
    - UUID unique pour identification cloud
    - Timestamps automatiques de création/modification
    - Manager personnalisé pour requêtes optimisées
    """
    uuid = models.UUIDField(
        default=uuid.uuid4, 
        editable=False, 
        unique=True,
        help_text="Identifiant unique universel pour l'intégration cloud"
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="Date et heure de création automatique"
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="Date et heure de dernière modification automatique"
    )
    
    # Manager par défaut
    objects = models.Manager()
    
    class Meta:
        abstract = True
        # Index pour optimiser les requêtes par date
        indexes = [
            models.Index(fields=['created_at']),
            models.Index(fields=['updated_at']),
        ]

class CompanyRelatedModel(BaseModel):
    """
    Modèle de base pour les entités liées à une entreprise fournisseur.
    
    NOTE: Company fait référence aux FOURNISSEURS/FABRICANTS, 
    pas à un système multi-tenant. Chaque enregistrement peut 
    optionnellement être lié à un fournisseur spécifique.
    """
    company = models.ForeignKey(
        'Company', 
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="Fournisseur/Fabricant associé (optionnel)"
    )
    
    # Manager standard 
    objects = BaseManager()
    
    class Meta:
        abstract = True
        # Index pour optimiser les requêtes par fournisseur
        indexes = [
            models.Index(fields=['company']),
        ]

class NamedModel(BaseModel):
    """
    Modèle de base abstrait pour les entités nommées.
    
    Fournit :
    - Champ nom standardisé
    - Méthode __str__ automatique
    - Manager avec recherche par nom
    - Pas de lien automatique avec fournisseurs
    """
    name = models.CharField(
        max_length=128,
        help_text="Nom descriptif de l'entité"
    )
    
    # Manager spécialisé pour les modèles nommés
    objects = NamedModelManager()
    
    class Meta:
        abstract = True
        # Index pour optimiser la recherche par nom
        indexes = [
            models.Index(fields=['name']),
        ]

    def __str__(self):
        return self.name

# =========================
# CONCRETE MODELS
# =========================


class Company(BaseModel):
    """
    Entreprise Fournisseur/Fabricant.
    
    Représente les fournisseurs, fabricants et laboratoires 
    pharmaceutiques qui approvisionnent la pharmacie.
    N'est PAS utilisé pour le multi-tenant.
    """
    name = models.CharField(
        max_length=128,
        help_text="Nom du fournisseur/fabricant"
    )
    phone = models.CharField(
        max_length=32, 
        blank=True, 
        null=True,
        help_text="Numéro de téléphone du fournisseur"
    )
    address = models.CharField(
        max_length=256, 
        blank=True, 
        null=True,
        help_text="Adresse du fournisseur"
    )
    supplier_license = models.CharField(
        max_length=64, 
        blank=True, 
        null=True,
        help_text="Numéro de licence fournisseur/fabricant"
    )
    company_type = models.CharField(
        max_length=32, 
        choices=[
            ('manufacturer', 'Fabricant'),
            ('distributor', 'Distributeur'), 
            ('wholesaler', 'Grossiste'),
            ('laboratory', 'Laboratoire')
        ],
        help_text="Type d'entreprise fournisseur"
    )# cree une table
    regulatory_body = models.CharField(
        max_length=64, 
        blank=True, 
        null=True,
        help_text="Organisme de réglementation du fournisseur"
    )
    is_preferred_supplier = models.BooleanField(
        default=False,
        help_text="Fournisseur privilégié"
    )
    credit_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Limite de crédit accordée"
    )
    payment_terms = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        help_text="Conditions de paiement (ex: 30 jours)"
    )
    website = models.URLField(
        max_length=128,
        blank=True,
        null=True,
        help_text="Site web du pays"
    )
    etiquette = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        help_text="Étiquette ou slogan du pays"
    )

    class Meta:
        db_table = "res_company"
        verbose_name = "Fournisseur/Fabricant"
        verbose_name_plural = "Fournisseurs/Fabricants"

    def __str__(self):
        return self.name

class Group(BaseModel):
    """
    Groupe d'utilisateurs (rôles et permissions).
    
    Définit les rôles et autorisations dans le système.
    Supporte l'héritage de permissions via implied_ids.
    """
    name = models.CharField(
        max_length=64,
        help_text="Nom du groupe/rôle"
    )
    category = models.CharField(
        max_length=64, 
        blank=True, 
        null=True,
        help_text="Catégorie du groupe (ex: pharmacie, administration)"
    )# cree une table
    implied_ids = models.ManyToManyField(
        'self', 
        blank=True, 
        symmetrical=False, 
        related_name='implied_by',
        help_text="Groupes automatiquement hérités"
    )

    class Meta:
        db_table = "res_group"
        verbose_name = "Groupe"
        verbose_name_plural = "Groupes"

    def __str__(self):
        return self.name

class User(BaseModel, TrackingMixin):
    """
    Utilisateur du système (pharmacien, assistant, admin...).
    
    Représente tous les utilisateurs pouvant accéder au système.
    Les utilisateurs ne sont PAS liés à une "company" car ils 
    appartiennent à LA pharmacie (propriétaire du système).
    """
    login = models.CharField(
        max_length=64, 
        unique=True,
        help_text="Identifiant de connexion unique"
    )
    name = models.CharField(
        max_length=128,
        help_text="Nom complet de l'utilisateur"
    )
    partner = models.ForeignKey(
        'partner.Partner', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='users',
        help_text="Partenaire associé (optionnel)"
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Indique si l'utilisateur peut se connecter"
    )
    last_login = models.DateTimeField(
        blank=True, 
        null=True,
        help_text="Date et heure de dernière connexion"
    )
    groups = models.ManyToManyField(
        Group, 
        blank=True, 
        related_name='users',
        help_text="Groupes/rôles assignés à l'utilisateur"
    )
    role = models.CharField(
        max_length=32, 
        choices=[
            ('pharmacist', 'Pharmacien'),
            ('assistant', 'Assistant'),
            ('cashier', 'Caissier'),
            ('admin', 'Administrateur')
        ],
        help_text="Rôle principal dans la pharmacie"
    ) # cree une table
    pharmacist_license = models.CharField(
        max_length=64, 
        blank=True, 
        null=True,
        help_text="Numéro de licence de pharmacien (si applicable)"
    )
    shift_schedule = models.TextField(
        blank=True, 
        null=True,
        help_text="Planning des horaires de travail"
    )
    phone = models.CharField(
        max_length=32, 
        blank=True, 
        null=True,
        help_text="Numéro de téléphone personnel"
    )

    class Meta:
        db_table = "res_user"
        verbose_name = "Utilisateur"
        verbose_name_plural = "Utilisateurs"

    def __str__(self):
        return self.name
    
    def is_pharmacist(self):
        """Vérifie si l'utilisateur est un pharmacien qualifié."""
        return self.role == 'pharmacist' and self.pharmacist_license

    def can_dispense_controlled_substances(self):
        """Vérifie si l'utilisateur peut dispenser des substances contrôlées."""
        return self.is_pharmacist() and self.is_active

#  a appliquer a user et company plus tard
class Country(BaseModel):
    """
    Pays pour la gestion des adresses internationales.
    """
    name = models.CharField(
        max_length=64,
        help_text="Nom du pays"
    )
    code = models.CharField(
        max_length=8,
        help_text="Code ISO du pays"
    )
    

    class Meta:
        db_table = "res_country"
        verbose_name = "Pays"
        verbose_name_plural = "Pays"

    def __str__(self):
        return self.name

class CountryState(BaseModel):
    """
    Région/État d'un pays pour addresses détaillées.
    """
    name = models.CharField(
        max_length=64,
        help_text="Nom de la région/état"
    )
    country = models.ForeignKey(
        Country, 
        on_delete=models.CASCADE, 
        related_name='states',
        help_text="Pays parent"
    )

    class Meta:
        db_table = "res_country_state"
        verbose_name = "Région/État"
        verbose_name_plural = "Régions/États"

    def __str__(self):
        return self.name

