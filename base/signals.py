"""
signals.py - Signaux Django pour l'automatisation

Ce module contient tous les signaux Django pour automatiser :
- Le tracking des modifications (TrackingMixin)
- L'audit trail (AuditMixin) 
- Les notifications système
- La validation automatique des données pharmaceutiques
- La gestion des versions
"""

from django.db.models.signals import pre_save, post_save, pre_delete, post_delete
from django.dispatch import receiver
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

# Import des modèles qui utilisent les mixins
from base.models import CompanyRelatedModel, TrackingMixin, AuditMixin, VersioningMixin
from products.models import ProductTemplate, Product

import threading

# Thread-local storage pour stocker l'utilisateur actuel
_thread_locals = threading.local()

def get_current_user():
    """
    Récupère l'utilisateur actuel depuis le thread local.
    Utilisé par les signaux pour automatiser le tracking.
    """
    return getattr(_thread_locals, 'user', None)

def set_current_user(user):
    """
    Définit l'utilisateur actuel dans le thread local.
    À appeler dans le middleware ou les vues.
    """
    _thread_locals.user = user

# =========================
# SIGNAUX POUR TRACKING AUTOMATIQUE
# =========================

@receiver(pre_save)
def auto_set_tracking_user(sender, instance, **kwargs):
    """
    Signal automatique pour définir l'utilisateur de tracking.
    
    S'exécute avant chaque sauvegarde pour automatiquement
    remplir les champs created_by et updated_by.
    """
    # Vérifier si le modèle utilise TrackingMixin
    if hasattr(instance, 'created_by') and hasattr(instance, 'updated_by'):
        current_user = get_current_user()
        
        if current_user:
            # Si c'est une création (pas de pk)
            if not instance.pk:
                instance.created_by = current_user
            
            # Toujours mettre à jour updated_by
            instance.updated_by = current_user

@receiver(pre_save)
def auto_audit_trail(sender, instance, **kwargs):
    """
    Signal automatique pour l'audit trail.
    
    Enregistre automatiquement les modifications importantes
    dans le journal d'audit.
    """
    # Vérifier si le modèle utilise AuditMixin
    if hasattr(instance, 'add_audit_entry'):
        current_user = get_current_user()
        
        # Si c'est une création
        if not instance.pk:
            instance.add_audit_entry(
                action="CREATED",
                user=current_user,
                details=f"New {sender.__name__} created"
            )
        else:
            # C'est une modification - comparer avec la version en DB
            try:
                old_instance = sender.objects.get(pk=instance.pk)
                changes = []
                
                # Détecter les changements dans les champs importants
                for field in instance._meta.fields:
                    if field.name in ['created_at', 'updated_at', 'audit_trail']:
                        continue
                    
                    old_value = getattr(old_instance, field.name, None)
                    new_value = getattr(instance, field.name, None)
                    
                    if old_value != new_value:
                        changes.append(f"{field.name}: {old_value} → {new_value}")
                
                if changes:
                    instance.add_audit_entry(
                        action="UPDATED",
                        user=current_user,
                        details="; ".join(changes)
                    )
            except sender.DoesNotExist:
                pass

# =========================
# SIGNAUX SPÉCIFIQUES AUX PRODUITS PHARMACEUTIQUES
# =========================

@receiver(pre_save, sender=ProductTemplate)
@receiver(pre_save, sender=Product)
def validate_pharmaceutical_data(sender, instance, **kwargs):
    """
    Validation automatique des données pharmaceutiques.
    
    Vérifie la cohérence des données avant sauvegarde :
    - Dates d'expiration valides
    - Substances contrôlées nécessitent prescription
    - Conformité réglementaire
    """
    # Validation des dates d'expiration
    if hasattr(instance, 'expiration_date') and instance.expiration_date:
        if instance.expiration_date <= timezone.now().date():
            raise ValidationError(
                f"Date d'expiration invalide pour {instance}: "
                f"{instance.expiration_date} est dans le passé"
            )
    
    # Validation des substances contrôlées
    if hasattr(instance, 'controlled_substance') and instance.controlled_substance:
        if not getattr(instance, 'requires_prescription', False):
            raise ValidationError(
                f"Substance contrôlée {instance} doit nécessiter une prescription"
            )
    
    # Validation du dosage pour substances contrôlées
    if hasattr(instance, 'controlled_substance') and instance.controlled_substance:
        if not getattr(instance, 'strength', None):
            raise ValidationError(
                f"Substance contrôlée {instance} doit avoir un dosage défini"
            )

@receiver(post_save, sender=ProductTemplate)
def notify_product_template_changes(sender, instance, created, **kwargs):
    """
    Notification automatique des changements de produits.
    
    Envoie des notifications lors de :
    - Création de nouveaux produits
    - Modification de produits existants
    - Changements de prix importants
    """
    if created:
        # Nouveau produit créé
        print(f"NOTIFICATION: Nouveau produit créé - {instance.name}")
        # Ici on pourrait envoyer un email, créer une tâche, etc.
    else:
        # Produit modifié - vérifier les changements de prix
        try:
            old_instance = sender.objects.get(pk=instance.pk)
            if hasattr(instance, 'list_price') and hasattr(old_instance, 'list_price'):
                price_change = abs(instance.list_price - old_instance.list_price)
                if price_change > 0:
                    percentage_change = (price_change / old_instance.list_price) * 100
                    if percentage_change > 10:  # Changement > 10%
                        print(f"NOTIFICATION: Changement de prix important pour {instance.name}: "
                              f"{old_instance.list_price} → {instance.list_price} "
                              f"({percentage_change:.1f}%)")
        except sender.DoesNotExist:
            pass

# =========================
# SIGNAUX POUR VERSIONING AUTOMATIQUE
# =========================

@receiver(pre_save)
def auto_versioning_for_critical_changes(sender, instance, **kwargs):
    """
    Versioning automatique pour les changements critiques.
    
    Crée automatiquement une nouvelle version si des champs
    critiques sont modifiés sur des modèles sensibles.
    """
    # Vérifier si le modèle utilise VersioningMixin
    if hasattr(instance, 'create_new_version') and instance.pk:
        # Champs critiques qui déclenchent un versioning
        critical_fields = []
        
        if sender == ProductTemplate:
            critical_fields = ['therapeutic_class', 'controlled_substance', 'requires_prescription']
        elif sender == Product:
            critical_fields = ['lot_number', 'expiration_date']
        
        if critical_fields:
            try:
                old_instance = sender.objects.get(pk=instance.pk)
                needs_versioning = False
                
                for field_name in critical_fields:
                    if hasattr(instance, field_name):
                        old_value = getattr(old_instance, field_name, None)
                        new_value = getattr(instance, field_name, None)
                        
                        if old_value != new_value:
                            needs_versioning = True
                            break
                
                if needs_versioning:
                    current_user = get_current_user()
                    new_version = old_instance.create_new_version(user=current_user)
                    print(f"VERSIONING: Nouvelle version créée pour {sender.__name__} "
                          f"v{new_version.version_number}")
            
            except sender.DoesNotExist:
                pass

# =========================
# SIGNAUX POUR SUPPRESSION LOGIQUE
# =========================

@receiver(pre_delete)
def prevent_physical_deletion_with_audit(sender, instance, **kwargs):
    """
    Empêche la suppression physique et force la suppression logique.
    
    Pour les modèles utilisant AuditMixin, convertit automatiquement
    les suppressions physiques en suppressions logiques.
    """
    # Vérifier si le modèle utilise AuditMixin
    if hasattr(instance, 'soft_delete') and not getattr(instance, 'is_deleted', False):
        # Empêcher la suppression physique
        current_user = get_current_user()
        instance.soft_delete(user=current_user)
        
        # Empêcher la suppression physique en levant une exception
        # qui sera capturée silencieusement
        raise ValidationError("Suppression physique empêchée - suppression logique effectuée")

# =========================
# SIGNAUX POUR NOTIFICATIONS SYSTÈME
# =========================

@receiver(post_save)
def system_notifications(sender, instance, created, **kwargs):
    """
    Génère des notifications système automatiques.
    
    Surveille les événements importants et génère des alertes :
    - Produits proches de l'expiration
    - Stocks faibles
    - Nouveaux utilisateurs
    """
    # Notification pour les nouveaux utilisateurs
    if sender.__name__ == 'User' and created:
        print(f"NOTIFICATION: Nouvel utilisateur créé - {instance.name} ({instance.role})")
    
    # Vérification d'expiration pour les produits
    if hasattr(instance, 'expiration_date') and instance.expiration_date:
        days_until_expiration = (instance.expiration_date - timezone.now().date()).days
        
        if days_until_expiration <= 30 and days_until_expiration > 0:
            print(f"ALERTE: Produit {instance} expire dans {days_until_expiration} jours")
        elif days_until_expiration <= 0:
            print(f"ALERTE CRITIQUE: Produit {instance} est expiré depuis {abs(days_until_expiration)} jours")

# =========================
# MIDDLEWARE HELPER
# =========================

class CurrentUserMiddleware:
    """
    Middleware pour automatiquement définir l'utilisateur actuel
    dans le thread local pour utilisation par les signaux.
    
    À ajouter dans settings.MIDDLEWARE
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Définir l'utilisateur actuel si authentifié
        if hasattr(request, 'user') and request.user.is_authenticated:
            set_current_user(request.user)
        else:
            set_current_user(None)
        
        response = self.get_response(request)
        
        # Nettoyer après la requête
        set_current_user(None)
        
        return response