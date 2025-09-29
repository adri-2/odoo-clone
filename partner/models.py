import uuid
from django.db import models
from django.utils import timezone
from base.models import CompanyRelatedModel, BaseModel, Country, Company

# Create your models here.

# =========================
# PARTNER (PATIENT, FOURNISSEUR, MÉDECIN)
# =========================

class Partner(CompanyRelatedModel):
    """
    Partenaire : patient, fournisseur, médecin, etc.
    """
    name = models.CharField(max_length=128)
    is_company = models.BooleanField(default=False)
    company_type = models.CharField(max_length=32, blank=True, null=True)
    street = models.CharField(max_length=128, blank=True, null=True)
    city = models.CharField(max_length=64, blank=True, null=True)
    zip = models.CharField(max_length=16, blank=True, null=True)
    country = models.ForeignKey(Country, on_delete=models.SET_NULL, null=True, blank=True, related_name='partners')
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=32, blank=True, null=True)
    mobile = models.CharField(max_length=32, blank=True, null=True)
    supplier_rank = models.IntegerField(default=0)
    customer_rank = models.IntegerField(default=0)
    vat = models.CharField(max_length=32, blank=True, null=True)
    is_patient = models.BooleanField(default=False)
    is_supplier = models.BooleanField(default=False)
    is_doctor = models.BooleanField(default=False)
    medical_info = models.TextField(blank=True, null=True)
    emergency_contact = models.CharField(max_length=128, blank=True, null=True)
    insurance_provider = models.CharField(max_length=128, blank=True, null=True)
    blood_type = models.CharField(max_length=3, blank=True, null=True)
    chronic_conditions = models.TextField(blank=True, null=True)
    date_of_birth = models.DateField(blank=True, null=True)
    license_number = models.CharField(max_length=64, blank=True, null=True)
    gmp_certification = models.BooleanField(default=False)
    delivery_mode = models.CharField(max_length=32, blank=True, null=True)
    approved_drugs = models.TextField(blank=True, null=True)

    class Meta:
        db_table = "res_partner"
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
