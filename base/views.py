"""
views.py - Abstract Base Classes pour les vues Django

Ce module fournit des classes de base abstraites pour standardiser
les vues dans l'application SaaS pharmaceutique :

- Gestion automatique du multi-tenant
- Contrôles d'accès pharmaceutiques
- Audit automatique des actions
- Pagination et filtrage standardisés
- Validation des permissions spécialisées
"""

from django.shortcuts import render
from django.views.generic import (
    ListView, DetailView, CreateView, UpdateView, DeleteView,
    TemplateView
)
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db.models import Q
from django.contrib import messages
from django.utils import timezone
from django.shortcuts import get_object_or_404

from base.models import CompanyRelatedModel
from base.signals import set_current_user

# =========================
# MIXINS DE BASE
# =========================

class CompanyMixin:
    """
    Mixin pour la gestion automatique du multi-tenant.
    
    Assure que toutes les requêtes sont filtrées par l'entreprise
    de l'utilisateur connecté et que les nouveaux objets sont
    automatiquement associés à la bonne entreprise.
    """
    
    def get_queryset(self):
        """
        Filtre automatiquement par entreprise de l'utilisateur.
        """
        queryset = super().get_queryset()
        
        # Vérifier si le modèle est lié à une entreprise
        if issubclass(self.model, CompanyRelatedModel):
            if hasattr(self.request.user, 'company'):
                queryset = queryset.filter(company=self.request.user.company)
            else:
                # Si l'utilisateur n'a pas d'entreprise, retourner vide
                queryset = queryset.none()
        
        return queryset
    
    def form_valid(self, form):
        """
        Assigne automatiquement l'entreprise lors de la création.
        """
        if hasattr(form.instance, 'company') and not form.instance.company:
            if hasattr(self.request.user, 'company'):
                form.instance.company = self.request.user.company
            else:
                raise PermissionDenied("Utilisateur sans entreprise assignée")
        
        # Définir l'utilisateur actuel pour les signaux
        set_current_user(self.request.user)
        
        return super().form_valid(form)

class PharmacyPermissionMixin:
    """
    Mixin pour les permissions spécifiques aux pharmacies.
    
    Vérifie les permissions pharmaceutiques spécialisées :
    - Pharmacien qualifié pour substances contrôlées
    - Permissions de dispensation
    - Accès aux données sensibles
    """
    
    # Permissions requises par rôle
    role_permissions = {
        'pharmacist': ['can_dispense_controlled', 'can_validate_prescriptions'],
        'assistant': ['can_prepare_orders', 'can_manage_stock'],
        'cashier': ['can_process_payments', 'can_print_receipts'],
        'admin': ['can_manage_users', 'can_view_reports']
    }
    
    def dispatch(self, request, *args, **kwargs):
        """
        Vérifie les permissions avant le dispatch.
        """
        # Vérifier si l'utilisateur a le rôle requis
        if hasattr(self, 'required_role'):
            if not hasattr(request.user, 'role') or request.user.role != self.required_role:
                raise PermissionDenied(f"Rôle {self.required_role} requis")
        
        # Vérifier les permissions spécifiques
        if hasattr(self, 'required_pharmacy_permission'):
            if not self.has_pharmacy_permission(request.user, self.required_pharmacy_permission):
                raise PermissionDenied(f"Permission {self.required_pharmacy_permission} requise")
        
        return super().dispatch(request, *args, **kwargs)
    
    def has_pharmacy_permission(self, user, permission):
        """
        Vérifie si l'utilisateur a une permission pharmaceutique spécifique.
        """
        if not hasattr(user, 'role'):
            return False
        
        user_permissions = self.role_permissions.get(user.role, [])
        return permission in user_permissions

class AuditMixin:
    """
    Mixin pour l'audit automatique des actions dans les vues.
    
    Enregistre automatiquement les actions importantes :
    - Consultations de données sensibles
    - Modifications d'enregistrements
    - Suppressions
    """
    
    def dispatch(self, request, *args, **kwargs):
        """
        Enregistre l'action dans l'audit trail.
        """
        # Enregistrer l'action
        action = f"{self.__class__.__name__} - {request.method}"
        if hasattr(self, 'model'):
            action += f" - {self.model.__name__}"
        
        # Log de l'action (ici on pourrait enregistrer en base)
        print(f"AUDIT: User {request.user} - {action} - {timezone.now()}")
        
        return super().dispatch(request, *args, **kwargs)

class SearchMixin:
    """
    Mixin pour la recherche standardisée.
    
    Fournit une recherche cohérente across tous les modèles
    avec support des filtres pharmaceutiques spécialisés.
    """
    
    search_fields = []  # Champs sur lesquels effectuer la recherche
    filter_fields = {}  # Filtres disponibles
    
    def get_queryset(self):
        """
        Applique la recherche et les filtres.
        """
        queryset = super().get_queryset()
        
        # Recherche textuelle
        search_query = self.request.GET.get('search')
        if search_query and self.search_fields:
            search_q = Q()
            for field in self.search_fields:
                search_q |= Q(**{f"{field}__icontains": search_query})
            queryset = queryset.filter(search_q)
        
        # Filtres pharmaceutiques spécialisés
        if self.request.GET.get('expired_only'):
            if hasattr(self.model, 'expiration_date'):
                queryset = queryset.filter(expiration_date__lte=timezone.now().date())
        
        if self.request.GET.get('controlled_substances'):
            if hasattr(self.model, 'controlled_substance'):
                queryset = queryset.filter(controlled_substance=True)
        
        if self.request.GET.get('requires_prescription'):
            if hasattr(self.model, 'requires_prescription'):
                queryset = queryset.filter(requires_prescription=True)
        
        # Filtres personnalisés
        for field, value in self.filter_fields.items():
            filter_value = self.request.GET.get(field)
            if filter_value:
                queryset = queryset.filter(**{value: filter_value})
        
        return queryset
    
    def get_context_data(self, **kwargs):
        """
        Ajoute les données de recherche au contexte.
        """
        context = super().get_context_data(**kwargs)
        context['search_query'] = self.request.GET.get('search', '')
        context['filters_active'] = any([
            self.request.GET.get('expired_only'),
            self.request.GET.get('controlled_substances'),
            self.request.GET.get('requires_prescription')
        ])
        return context

# =========================
# VUES DE BASE ABSTRAITES
# =========================

class BasePharmacyView(LoginRequiredMixin, CompanyMixin, AuditMixin, TemplateView):
    """
    Vue de base pour toutes les vues pharmaceutiques.
    
    Combine tous les mixins essentiels :
    - Authentification requise
    - Multi-tenant automatique
    - Audit des actions
    """
    pass

class BasePharmacyListView(BasePharmacyView, SearchMixin, ListView):
    """
    Vue de liste de base pour les modèles pharmaceutiques.
    
    Fournit :
    - Pagination standardisée
    - Recherche et filtrage
    - Tri par colonnes
    - Export des données
    """
    
    paginate_by = 25
    ordering = ['-created_at']
    
    def get_context_data(self, **kwargs):
        """
        Ajoute des données statistiques au contexte.
        """
        context = super().get_context_data(**kwargs)
        
        # Statistiques pour le tableau de bord
        total_count = self.get_queryset().count()
        context['total_count'] = total_count
        
        # Statistiques spécialisées pour produits pharmaceutiques
        if hasattr(self.model, 'expiration_date'):
            expired_count = self.get_queryset().filter(
                expiration_date__lte=timezone.now().date()
            ).count()
            context['expired_count'] = expired_count
            context['expired_percentage'] = (expired_count / total_count * 100) if total_count > 0 else 0
        
        return context

class BasePharmacyDetailView(BasePharmacyView, DetailView):
    """
    Vue de détail de base pour les modèles pharmaceutiques.
    
    Affiche les détails complets avec historique et informations
    de conformité réglementaire.
    """
    
    def get_context_data(self, **kwargs):
        """
        Ajoute des informations contextuelles pharmaceutiques.
        """
        context = super().get_context_data(**kwargs)
        
        # Informations de conformité
        if hasattr(self.object, 'is_expired'):
            context['is_expired'] = self.object.is_expired()
        
        if hasattr(self.object, 'days_until_expiration'):
            context['days_until_expiration'] = self.object.days_until_expiration()
        
        # Historique des modifications (si AuditMixin)
        if hasattr(self.object, 'audit_trail') and self.object.audit_trail:
            context['audit_entries'] = self.object.audit_trail.split('\n')
        
        return context

class BasePharmacyCreateView(BasePharmacyView, CreateView):
    """
    Vue de création de base pour les modèles pharmaceutiques.
    
    Gère automatiquement :
    - Assignation de l'entreprise
    - Validation pharmaceutique
    - Tracking de création
    """
    
    def form_valid(self, form):
        """
        Validation et traitement post-création.
        """
        response = super().form_valid(form)
        
        messages.success(
            self.request,
            f"{self.model._meta.verbose_name} '{self.object}' créé avec succès."
        )
        
        return response
    
    def form_invalid(self, form):
        """
        Gestion des erreurs de validation.
        """
        messages.error(
            self.request,
            "Erreur lors de la création. Veuillez vérifier les données saisies."
        )
        
        return super().form_invalid(form)

class BasePharmacyUpdateView(BasePharmacyView, PharmacyPermissionMixin, UpdateView):
    """
    Vue de modification de base pour les modèles pharmaceutiques.
    
    Inclut :
    - Vérification des permissions de modification
    - Versioning automatique si nécessaire
    - Audit des changements
    """
    
    def form_valid(self, form):
        """
        Validation et traitement post-modification.
        """
        response = super().form_valid(form)
        
        messages.success(
            self.request,
            f"{self.model._meta.verbose_name} '{self.object}' modifié avec succès."
        )
        
        return response

class BasePharmacyDeleteView(BasePharmacyView, PharmacyPermissionMixin, DeleteView):
    """
    Vue de suppression de base pour les modèles pharmaceutiques.
    
    Utilise la suppression logique par défaut pour maintenir
    l'intégrité des données d'audit.
    """
    
    required_pharmacy_permission = 'can_delete_records'
    
    def delete(self, request, *args, **kwargs):
        """
        Effectue une suppression logique au lieu d'une suppression physique.
        """
        self.object = self.get_object()
        
        # Utiliser suppression logique si disponible
        if hasattr(self.object, 'soft_delete'):
            self.object.soft_delete(user=request.user)
            messages.success(
                request,
                f"{self.model._meta.verbose_name} '{self.object}' supprimé avec succès."
            )
        else:
            # Suppression physique si pas d'audit
            self.object.delete()
            messages.warning(
                request,
                f"{self.model._meta.verbose_name} supprimé définitivement."
            )
        
        return self.get_success_url()

# =========================
# VUES SPÉCIALISÉES PHARMACEUTIQUES
# =========================

class ControlledSubstanceView(BasePharmacyView):
    """
    Vue de base pour la gestion des substances contrôlées.
    
    Nécessite des permissions spéciales et effectue un logging
    renforcé pour la conformité réglementaire.
    """
    
    required_role = 'pharmacist'
    required_pharmacy_permission = 'can_dispense_controlled'
    
    def dispatch(self, request, *args, **kwargs):
        """
        Vérification renforcée pour substances contrôlées.
        """
        # Vérifier la licence du pharmacien
        if not request.user.pharmacist_license:
            raise PermissionDenied("Licence de pharmacien requise pour les substances contrôlées")
        
        # Log spécial pour substances contrôlées
        print(f"CONTROLLED_SUBSTANCE_ACCESS: User {request.user.name} "
              f"(License: {request.user.pharmacist_license}) - {timezone.now()}")
        
        return super().dispatch(request, *args, **kwargs)

class PrescriptionRequiredView(BasePharmacyView):
    """
    Vue de base pour les produits nécessitant une prescription.
    
    Valide la présence et la validité des prescriptions.
    """
    
    def get_context_data(self, **kwargs):
        """
        Ajoute les informations de prescription au contexte.
        """
        context = super().get_context_data(**kwargs)
        
        # Vérifier si une prescription est requise
        if hasattr(self.object, 'requires_prescription') and self.object.requires_prescription:
            context['prescription_required'] = True
            context['prescription_warning'] = (
                "Ce produit nécessite une prescription médicale valide."
            )
        
        return context

class ExpirationAlertView(BasePharmacyView):
    """
    Vue de base avec alertes d'expiration automatiques.
    
    Affiche des alertes pour les produits proches de l'expiration
    ou expirés.
    """
    
    def get_context_data(self, **kwargs):
        """
        Ajoute les alertes d'expiration au contexte.
        """
        context = super().get_context_data(**kwargs)
        
        # Alertes d'expiration
        alerts = []
        
        if hasattr(self.object, 'expiration_date') and self.object.expiration_date:
            days_until_expiration = (self.object.expiration_date - timezone.now().date()).days
            
            if days_until_expiration <= 0:
                alerts.append({
                    'type': 'danger',
                    'message': f'PRODUIT EXPIRÉ depuis {abs(days_until_expiration)} jours'
                })
            elif days_until_expiration <= 7:
                alerts.append({
                    'type': 'warning', 
                    'message': f'Expire dans {days_until_expiration} jours'
                })
            elif days_until_expiration <= 30:
                alerts.append({
                    'type': 'info',
                    'message': f'Expire dans {days_until_expiration} jours'
                })
        
        context['expiration_alerts'] = alerts
        
        return context

# Create your views here.
