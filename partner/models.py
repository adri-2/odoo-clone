from django.db import models

from base.models import BaseModel, Country

# Create your models here.

# =========================
# PARTNER (PATIENT, FOURNISSEUR, MÉDECIN)
# =========================

class Partner(BaseModel):
    """
    Partenaire : patient, fournisseur, médecin, etc.
    Ce modèle représente un contact ou une entité (personne physique ou société).
    """

    # =========================
    # IDENTIFICATION & TYPE
    # =========================
    name = models.CharField(max_length=128)  # Nom du partenaire
    is_company = models.BooleanField(default=False)  # True si le partenaire est une société
    company_type = models.CharField(max_length=32, blank=True, null=True)  # Type : "person" / "company" # cree une table
    vat = models.CharField(max_length=32, blank=True, null=True)  # Numéro de TVA / fiscal

    # =========================
    # ADRESSE & CONTACT
    # =========================
    street = models.CharField(max_length=128, blank=True, null=True)  # Rue
    city = models.CharField(max_length=64, blank=True, null=True)  # Ville
    zip = models.CharField(max_length=16, blank=True, null=True)  # Code postal
    country = models.ForeignKey(
        Country, on_delete=models.SET_NULL, null=True, blank=True, related_name='partners'
    )  # Pays
    email = models.EmailField(blank=True, null=True)  # Email principal
    phone = models.CharField(max_length=32, blank=True, null=True)  # Téléphone fixe
    mobile = models.CharField(max_length=32, blank=True, null=True)  # Mobile

    # =========================
    # ROLE / TYPE DU PARTENAIRE
    # =========================
    is_patient = models.BooleanField(default=False)  # True si c’est un patient
    is_supplier = models.BooleanField(default=False)  # True si fournisseur
    is_doctor = models.BooleanField(default=False)  # True si médecin
    customer_rank = models.IntegerField(default=0)  # Indique le niveau d’activité client
    supplier_rank = models.IntegerField(default=0)  # Indique le niveau d’activité fournisseur

    # =========================
    # INFORMATIONS MEDICALES
    # =========================
    # medical_info = models.TextField(blank=True, null=True)  # Notes médicales générales
    # chronic_conditions = models.TextField(blank=True, null=True)  # Maladies chroniques
    # blood_type = models.CharField(max_length=3, blank=True, null=True)  # Groupe sanguin
    # date_of_birth = models.DateField(blank=True, null=True)  # Date de naissance
    # emergency_contact = models.CharField(max_length=128, blank=True, null=True)  # Contact d’urgence
    insurance_provider = models.CharField(max_length=128, blank=True, null=True)  # Assurance santé

    # =========================
    # INFORMATIONS PROFESSIONNELLES
    # =========================
    license_number = models.CharField(max_length=64, blank=True, null=True)  # Numéro de licence (médecin)
    gmp_certification = models.BooleanField(default=False)  # Certif. GMP (fournisseur pharma)
    delivery_mode = models.CharField(max_length=32, blank=True, null=True)  # Mode de livraison préféré # cree une table
    # approved_drugs = models.TextField(blank=True, null=True)  # Médicaments approuvés pour le partenaire 

    # =========================
    # META & REPRÉSENTATION
    # =========================
    class Meta:
        db_table = "res_partner"  # Nom exact de la table (compatible Odoo)
        verbose_name = "Partenaire"

    def __str__(self):
        return self.name

class PartnerBank(BaseModel):
    """
    Compte bancaire d'un partenaire.
    """
    partner = models.ForeignKey(Partner, on_delete=models.CASCADE, related_name='bank_accounts')
    bank = models.ForeignKey('Bank', on_delete=models.CASCADE, related_name='partner_banks')
    acc_number = models.CharField(max_length=64)
    iban = models.CharField(max_length=34, blank=True, null=True)
    bic = models.CharField(max_length=16, blank=True, null=True)

    class Meta:
        db_table = "res_partner_bank"
        verbose_name = "Compte bancaire partenaire"

    def __str__(self):
        return f"{self.partner} - {self.acc_number}"

class Bank(BaseModel):
    """
    Banque.
    """
    name = models.CharField(max_length=128)
    bic = models.CharField(max_length=16, blank=True, null=True)
    country = models.ForeignKey(Country, on_delete=models.SET_NULL, null=True, blank=True, related_name='banks')

    class Meta:
        db_table = "res_bank"
        verbose_name = "Banque"

    def __str__(self):
        return self.name
