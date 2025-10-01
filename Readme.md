---

# 📦 StockCare – Gestion intelligente des stocks hospitaliers

## 🚀 Présentation

**StockCare** est une solution avancée pour la gestion des stocks médicaux, adaptée aux hôpitaux, cliniques et structures de santé. Elle assure un suivi en temps réel des médicaments, consommables et équipements, permettant d’éviter les ruptures, d’optimiser les commandes et de garantir une traçabilité complète.

**Technologies utilisées :**
- **Backend :** Django REST Framework (API sécurisée et évolutive)
- **Frontend :** React.js (interface moderne et dynamique)
- **Mobile (à venir) :** React Native

---

## 🎯 Objectifs

- Optimiser la gestion des stocks médicaux
- Réduire les pertes dues à la péremption ou au surstockage
- Assurer une traçabilité précise des mouvements (entrées, sorties, transferts)
- Faciliter la prise de décision grâce à des rapports et statistiques visuels

---

## 🛠️ Fonctionnalités

1. **Gestion des produits**

- CRUD complet (création, modification, suppression)
- Catégorisation : médicaments, consommables, matériels
- Fiches détaillées (nom, référence, date d’expiration, quantité, fournisseur)

2. **Mouvements de stock**

- Entrées (achats, dons)
- Sorties (consommation, distribution)
- Transferts entre départements

3. **Seuils & alertes**

- Seuils minimum personnalisables par produit
- Notifications automatiques en cas de rupture ou surstock

4. **Rapports & statistiques**

- Historique des mouvements
- Rapports périodiques (mensuels, hebdomadaires)
- Visualisations graphiques (barres, camemberts)

5. **Gestion des utilisateurs & sécurité**

- Rôles : Admin, Pharmacien, Médecin
- Authentification sécurisée (JWT)
- Permissions granulaires

---

## 🏗️ Architecture technique

- **Backend (Django REST Framework)**

  - API RESTful robuste
  - Authentification JWT
  - Base de données PostgreSQL
  - Tests unitaires avec `pytest`

- **Frontend (React.js)**

  - React + Vite pour un développement rapide
  - TailwindCSS pour un design épuré
  - Axios pour la communication avec l’API
  - React Query pour la gestion des états asynchrones

- **Évolutions prévues**
  - Application mobile (React Native)
  - Notifications push pour alertes critiques

---

## 📅 Roadmap sur 3 mois

### Mois 1 : Conception & Backend

- [ ] Modélisation des données (Product, Category, StockMovement, User)
- [ ] Initialisation du projet Django + DRF
- [ ] Endpoints CRUD pour produits et catégories
- [ ] Authentification JWT
- [ ] Tests unitaires backend

### Mois 2 : Frontend (React.js)

- [ ] Setup React (Vite + Tailwind)
- [ ] Dashboard produits
- [ ] Formulaires d’ajout/modification
- [ ] Intégration API (Axios)
- [ ] Gestion des rôles utilisateurs

### Mois 3 : Avancées & Optimisation

- [ ] Module mouvements (entrées/sorties/transferts)
- [ ] Seuils & alertes automatiques
- [ ] Génération de rapports/statistiques
- [ ] Déploiement (Docker + Railway/Render/Heroku)
- [ ] Documentation finale & tests utilisateurs

---

## ⚙️ Installation rapide

### Backend

```bash
# Cloner le projet
git clone https://github.com/votre_repo/stockcare.git
cd stockcare/backend

# Créer et activer l'environnement virtuel
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# Installer les dépendances
pip install -r requirements.txt

# Appliquer les migrations
python manage.py migrate

# Lancer le serveur
python manage.py runserver
```

### Frontend

```bash
cd ../frontend

# Installer les dépendances
npm install

# Lancer le serveur React
npm run dev
```

---

## 👥 Utilisateurs cibles

- Hôpitaux publics et privés
- Cliniques de toute taille
- ONG médicales
- Pharmacies hospitalières

---

## 📌 Exemple d’API

### Créer un produit

`POST /api/products/`

```json
{
  "name": "Paracétamol 500mg",
  "category": "Médicament",
  "quantity": 200,
  "expiration_date": "2025-06-01",
  "supplier": "Laboratoire XYZ"
}
```

**Réponse :**

```json
{
  "id": 1,
  "name": "Paracétamol 500mg",
  "category": "Médicament",
  "quantity": 200,
  "expiration_date": "2025-06-01",
  "supplier": "Laboratoire XYZ",
  "created_at": "2025-09-23T21:00:00Z"
}
```

---

## 📚 Ressources

- [Django REST Framework](https://www.django-rest-framework.org/)
- [React.js](https://react.dev/)
- [TailwindCSS](https://tailwindcss.com/)
- [React Query](https://tanstack.com/query/latest)

---
