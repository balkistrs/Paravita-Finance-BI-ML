# Guide Complet de Présentation & Soutenance — Projet BI Financier & E-Commerce Pharmacie
**Auteur :** Balkis Trabelsi  
**Base Data Warehouse :** `BALKIS\MSSQLSERVER01` / `dw_nadine`  
**Période analysée :** `30/09/2024` au `30/04/2025` (`8` mois calendaires)

---

## 1. Pitch Exécutif (Introduction en 30 secondes)
> « Mon projet consiste à concevoir et industrialiser une **plateforme complète d'aide à la décision financière et commerciale** pour une pharmacie, depuis les extractions brutes ERP (CSV), jusqu'à un **Data Warehouse en étoile sous SQL Server (`dw_nadine`)**, alimenté par **SSIS**, exploité par un **tableau de bord exécutif Power BI à 6 pages**, et complété par une **plateforme web E-Commerce & Finance sous Django** connectée au même modèle métier. »

---

## 2. Diagnostic Initial & Problèmes Résolus (Ce qui ne fonctionnait pas avant)
Lors de l'audit de l'existant (`Integration Services Project4.sln`), le pipeline ne chargeait aucune donnée de faits :
1. **Faits vides (`0` lignes)** dans `Fact_Ventes_Details` et `Fact_Reglements_Tresorerie`.
2. **Duplication massive des dimensions** : `Dim_Client` (`4 558` lignes pour `94` clients uniques, soit `~48×`), `Dim_TypeDocument` (`3×`), `Dim_ModePaiement` (`12×`), `Dim_Region` (`1` seule ligne au lieu des `58` villes françaises).
3. **Risques critiques de double comptage financier** :
   - **`861` Bons de Livraison (`378 525,40 TTC`)** déjà refacturés dans `FactureClient` / `VenteComptoir` auraient gonflé le chiffre d'affaires de `+35 %`.
   - **Chevauchement Caisse / Trésorerie** : `100 %` des `9 707` opérations de caisse correspondent déjà aux `10 280` règlements de trésorerie (`PaymentId = Id`), ce qui doublait les encaissements.
   - **Lignes HTML non-produits (`1 038` lignes)** avec `ProductStock_Id = NULL` portant un prix fictif (`39,2595`).
   - **Confusion prix unitaire vs total ligne** (`SumPrixNetHt`), perte du `PaymentMode_Id` dans les CSV intermédiaires, et **`100 %` des clients forcés en `N/A`** au lieu d'être rattachés à `Company_Id`.

---

## 3. Architecture Technique Mise en Place (4 Couches)

### Couche 1 — Data Warehouse SQL Server (`dw_nadine`)
- **Sauvegarde non destructive** dans le schéma `[backup]` (`*_20261205`).
- **Schéma en Étoile propre (`0` doublon, `0` orphelin sur les 13 clés étrangères)** :
  - **7 Dimensions :** `Dim_Date` (`4 019` jours), `Dim_Client` (`149` clients + `CL0002 Client Comptoir` + `54` comptes non référencés), `Dim_Region` (`59` zones : `58` villes françaises + `-1 Inconnu`), `Dim_Produit` (`8 120` articles dont `7 733` catalogue et `386` hors catalogue soldés), `Dim_TypeDocument` (`51`), `Dim_ModePaiement` (`7`), `Dim_Caisse` (`7`).
  - **3 Tables de Faits :**
    1. `Fact_Ventes_Details` (`29 746` lignes de vente nettoyées, grain = 1 ligne document, indicateurs `EstBLDejaFacture` et `EstChiffreAffairesValide`).
    2. `Fact_Reglements_Tresorerie` (`10 280` mouvements de trésorerie dédoublonnés, avec `EstOperationCaisse`, `EstSupprime`, `SensFlux`).
    3. `Fact_Paiements` (`10 899` paiements, couvrant notamment les `719` règlements clients antérieurs au démarrage de la caisse le `12/10/2024`).
  - **Gouvernance & Audit ETL :** `dbo.ETL_Execution_Log` (`32` journaux) et `dbo.ETL_Rejected_Records` (`8 959` lignes tracées/rejetées).

### Couche 2 — Pipeline ETL SSIS (`Pharmacy_DW_ETL.sln`)
- Orchestration séquentielle stricte via `0_Master_ETL.dtsx` :
  - `1_Staging_Load.dtsx` : `TRUNCATE` + chargement UTF-8 des `13` tables de staging + routage des rejets.
  - `2_Dimensions_Load.dtsx` : `Lookup` anti-doublon + `sp_Enrich_Dimensions_After_SSIS` (SCD Type 1, normalisation texte, géolocalisation `RegionKey`).
  - `3_Facts_Load.dtsx` : `Conditional Split`, `5 Lookups`, calcul de marge brute uniquement là où le coût d'achat catalogue existe (`PrixAchatHT IS NOT NULL`).
- Validé sans erreur ni avertissement sous `DTExec.exe /Validate` (`DTSER_SUCCESS (0)`).

### Couche 3 — Modèle Sémantique & Dashboard Power BI (`Pharmacy_Financial_BI.pbip`)
- **`72` mesures DAX** organisées en `9` dossiers (`Revenue & Sales`, `Margin & Cost Coverage`, `Time Intelligence`, `Collections & Payments`, `Treasury & Cash Flow`, `Customers & Geography`, `Products & Pareto`, `Anomaly & Audit Rules`, `Dynamic Titles & Insights`).
- **6 Pages Exécutives + Tooltip dynamique (`p07`) + Drill-Through (`NomClient`, `Designation`)** :
  1. **01 Executive Overview :** KPI financiers, tendance CA vs Encaissements, Flux de trésorerie mensuels, Top 8 Produits, Carte géographique France des clients, Répartition par Famille de produits.
  2. **02 Product Analytics :** Top 10 CA, Top 10 Quantités, Bottom 10 positifs, Barres de toutes les familles actives (`TOILETTE` `821,90K`, `Hors Catalogue` `170,46K`, `COMPLEMENTS ALIMENTAIRES` `49,51K`...), Courbe de Pareto, Matrice complète.
  3. **03 Customer & Geo :** Carte Azure Maps France (`Paris 304,96K` pour `30` clients, `Toulouse`, `Lille`, `Lyon`, `Marseille`), Top 10 clients CA & commandes, Part Comptoir POS (`58,22 %`) vs Clients identifiés (`29,07 %`), Tableau d'intelligence client.
  4. **04 Treasury & Cash :** Encaissements (`+886,65K`) vs Décaissements (`-659,45K`), Trésorerie nette cumulée (`+227,20K`), Caisses vs Hors Caisse, Règles d'Audit instantanées (`178` anomalies détectées : `116` annulés/supprimés, `25` montants `>= 5 000`, `37` micro-mouvements `< 1`).
  5. **05 Financial Diagnostics :** Cascade (Waterfall) de trésorerie mensuelle, Taux de recouvrement (`89,3 %` : `941,54K` encaissés / `1,05M` facturés), Comparaison trimestrielle, Scorecard mensuel et note de périmètre comptable.
  6. **06 Transaction Explorer :** Top 10 plus gros / plus petits documents, explorateur détaillé multi-filtres & Drill-Through.

### Couche 4 — Plateforme Web E-Commerce & Finance Django (`django_ecommerce/`)
- Boutique e-commerce pharmaceutique + Espace Finance & Trésorerie intégré (créé par **Balkis Trabelsi**), reliant catalogue produits (`TOILETTE`, `COMPLEMENTS ALIMENTAIRES`, etc.), panier & passage de commande, facturation (`Facture` / `VenteComptoir`), règlements clients, et cockpit financier interactif temps réel.

---

## 4. Chiffres Clés à Citer Devant le Jury (Vérifiés)
| Indicateur | Valeur exacte | Explication |
|---|---:|---|
| **Chiffre d'affaires net (TTC)** | **`1 054 264,94`** (`892 657,42 HT`) | Hors `861` BL consolidés (`378 525,40 TTC`) et hors devis/achats |
| **Encaissements clients (`Fact_Paiements`)** | **`941 536,58`** (`89,3 %`) | Inclut les `719` paiements pré-caisse (`52 321,65`) |
| **Flux de trésorerie actifs (`Fact_Reglements_Tresorerie`)** | **Entrées `+886 651,98` / Sorties `-659 450,35`** | Flux net actif = **`+227 201,63`** (depuis le `12/10/2024`) |
| **Marge brute catalogue (périmètre couvert)** | **`42 721,25`** (**`5,7 %`**) | Calculée uniquement sur `83,8 %` du CA HT (`747 823,89 HT`) ayant un `PrixAchatHT` |
| **Lignes vendues sous le coût catalogue** | **`4 972`** sur `21 068` | Principalement liées aux remises (`20 %`) — alerte tarification |
| **Anomalies de trésorerie auditées** | **`178` mouvements** | `116` annulés/supprimés, `25` `>= 5 000`, `37` `< 1` |

---

## 5. Rigueur Scientifique & Limites Assumées (Point fort pour le jury !)
- **Aucun résultat net comptable inventé :** les exports ERP ne contiennent ni salaires, ni loyers, ni charges fixes ou amortissements ; la présentation assume honnêtement l'analyse sur **Marge Brute Catalogue (83,8 % couverte)** et **Flux de Trésorerie**.
- **Aucun coût unitaire fabriqué** sur les `14,5 %` de lignes hors catalogue (`PrixAchatHT = NULL`).
- **Transparence de l'audit :** les drapeaux d'anomalies sont des règles déterministes de revue de gestion, et non des accusations de fraude.

---

## 6. Corrections apportées le 11/12/2026 (à connaître pour la soutenance)
**Entrepôt (SSIS `3_Facts_Load.dtsx`)**
- Avant : `EstChiffreAffairesValide` excluait **tous** les bons de livraison, alors que seuls les `861` BL déjà refacturés devaient l'être. Les BL livrés mais **pas encore facturés** disparaissaient du CA, tandis que leurs paiements entraient dans les encaissements (taux de recouvrement surestimé).
- Maintenant : les BL non facturés (`EstBLDejaFacture = 0`) sont comptés dans le CA. **Relancer l'ETL puis actualiser Power BI** : le CA et le taux de recouvrement du tableau du § 4 vont changer ; reprendre les valeurs affichées après actualisation.

**Modèle Power BI**
- Les cartes des pages ML (p08 à p10) affichaient des valeurs tapées à la main, au mauvais format (ex. taux de recouvrement « 0,89 s », part gammes premium « 0 »). Elles sont maintenant **calculées** (recouvrement, marge, écart non encaissé, part du comptoir) ou lues dans les tables ML.
- Concentration client : le **client comptoir anonyme** (une seule fiche pour des milliers de passages) n'est plus compté comme un client. « Top 10 clients », « Nombre de clients » et « Panier moyen par client » portent sur les clients **identifiés** ; l'indice de faille est recalculé avec le même barème.
- Tables ML mises à jour avec le **notebook corrigé** (jointure produit par nom, sans fuite, découpage dans le temps) :
  - CA produit du trimestre suivant : **Ridge**, WAPE 72 % par produit (naïf 80 %), **6 % par famille**, R² = 0,71 ;
  - produits rentables (top 25 % de marge) : **régression logistique**, exactitude 78,6 % ;
  - impayés clients : **Gradient Boosting**, rappel 91,9 %, précision 90,8 % ;
  - encaissements journaliers : la **référence naïve** est gardée (aucun modèle ne la bat nettement) ;
  - Apriori au niveau marque, chaque règle reposant sur au moins 30 paniers.
- Colonnes de taux, prix unitaires et identifiants : plus de somme automatique.

**Règle de choix d'un modèle (réponse à « pourquoi ce modèle ? »)** : battre une référence naïve, ne pas surapprendre, ne pas biaiser le total de plus de 10 %, et à performance égale prendre le plus simple ; choix sur la validation croisée, confirmation sur le test.

**Encore à faire / à présenter avec prudence** : la prévision mensuelle « +11,2 % » (tendance sur 7 mois, non validée), les modèles « LiveRisk » et la segmentation produits (3 905 articles) ne viennent pas du notebook actuel ; les présenter comme indicatifs ou les recalculer.
