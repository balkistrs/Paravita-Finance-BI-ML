# 03 — Data Dictionary & Semantic Model Specification

**Database:** `BALKIS\MSSQLSERVER01` / `dw_nadine`  
**Power BI Project:** `powerbi/Pharmacy_Financial_BI.pbip` (TMDL Semantic Model + PBIR Report)

---

## 1. Star Schema Relationships

| From Table (Many `*`) | From Column | To Table (One `1`) | To Column | Filter Direction | Purpose |
|---|---|---|---|---|---|
| `Fact_Ventes_Details` | `DateKey` | `Dim_Date` | `DateKey` | Single (`Dim_Date → Fact`) | Sales calendar & time intelligence |
| `Fact_Ventes_Details` | `ClientKey` | `Dim_Client` | `ClientKey` | Single | Customer sales attribution |
| `Fact_Ventes_Details` | `ProduitKey` | `Dim_Produit` | `ProduitKey` | Single | Product, family & brand sales |
| `Fact_Ventes_Details` | `TypeDocKey` | `Dim_TypeDocument` | `TypeDocKey` | Single | Invoice / POS / Delivery / Credit note |
| `Fact_Ventes_Details` | `ModePaiementKey` | `Dim_ModePaiement` | `ModePaiementKey` | Single | Document-level payment method |
| `Dim_Client` | `RegionKey` | `Dim_Region` | `RegionKey` | Single | Geographical hierarchy (City → Dept → Region) |
| `Fact_Reglements_Tresorerie` | `DateKey` | `Dim_Date` | `DateKey` | Single | Cash movement date |
| `Fact_Reglements_Tresorerie` | `CaisseKey` | `Dim_Caisse` | `CaisseKey` | Single | Physical cash register vs external |
| `Fact_Reglements_Tresorerie` | `ModePaiementKey` | `Dim_ModePaiement` | `ModePaiementKey` | Single | Payment instrument |
| `Fact_Reglements_Tresorerie` | `ClientKey` | `Dim_Client` | `ClientKey` | Single | Customer cash receipt linkage |
| `Fact_Paiements` | `DateKey` | `Dim_Date` | `DateKey` | Single | Payment collection date |
| `Fact_Paiements` | `ClientKey` | `Dim_Client` | `ClientKey` | Single | Customer collection attribution |
| `Fact_Paiements` | `ModePaiementKey` | `Dim_ModePaiement` | `ModePaiementKey` | Single | Payment instrument |

---

## 2. Dimension Tables

### `dbo.Dim_Date` (4,019 rows in SQL; filtered to 2024–2025 = 731 contiguous days in Power BI)
- `DateKey` (`INT`, PK): `YYYYMMDD` (`-1` unknown).
- `FullDate` (`DATE`, Official Date Key): Calendar date.
- `Annee`, `Semestre`, `Trimestre`, `Mois`, `NomMois`, `Jour`, `JourSemaine`, `NomJour`, `EstWeekend`.
- `AnneeMois` (`YYYY-MM`, sorted by `AnneeMoisNum`), `TrimestreLabel` (`YYYY-T#`), `NomMoisCourt`.

### `dbo.Dim_Region` (59 rows: 58 French cities across 13 regions + `-1 Inconnu`)
- `RegionKey` (`INT`, PK), `Ville`, `CodeDepartement`, `Departement`, `Region`, `Pays`, `Latitude` (`DECIMAL(9,4)`), `Longitude` (`DECIMAL(9,4)`), `HasClients` (`BIT`).

### `dbo.Dim_Client` (149 rows: 93 catalog clients + `CL0002 Client Comptoir` + 54 unexported Sell `Company_Id`s + `N/A`)
- `ClientKey` (`INT IDENTITY`, PK), `CodeClient` (`UNIQUE`), `CompanyId` (`INT`), `NomClient`, `Adresse`, `CodePostal`, `Ville`, `Pays`, `Email`, `SoldeInitial`, `SoldeActuel`, `RegionKey` (`FK`), `EstClientIdentifie` (`BIT`), `SegmentClient` (`Particulier`, `Client Comptoir (POS)`, `Non référencé (Export)`, `Non identifié`).

### `dbo.Dim_Produit` (8,120 rows: 7,733 catalog SKUs + 386 inferred non-catalog sold SKUs + `N/A`)
- `ProduitKey` (`INT IDENTITY`, PK), `CodeProduit` (`UNIQUE`), `Designation`, `DesignationNormalisee`, `Famille`, `Marque`, `PrixAchatHT`, `PrixVenteHT`, `TauxTVA`, `PrixVenteTTC`, `Unite`, `EstCatalogue` (`BIT`: `1` = catalog with purchase cost, `0` = non-catalog with `PrixAchatHT = NULL`), `QuantiteStock`, `QuantiteAlerte`.

### `dbo.Dim_TypeDocument` (51 rows)
- `TypeDocKey` (`INT IDENTITY`, PK), `TypeDocId` (`UNIQUE`), `NomType`, `Libelle`, `EstVente`, `EstPayable`, `EstRemboursement`, `CategorieDocument`.

### `dbo.Dim_ModePaiement` (7 rows)
- `ModePaiementKey` (`INT IDENTITY`, PK), `ModePaiementId` (`UNIQUE`), `NomMode` (`Non spécifié`, `Chèque`, `Virement / Autre`, `Carte Bancaire`, `Crédit Client`, `Espèces`, `Jetons / Bon`), `CodeModeSysteme`.

### `dbo.Dim_Caisse` (7 rows: 6 physical cash registers + `0000...` Hors Caisse)
- `CaisseKey` (`INT IDENTITY`, PK), `CaisseId` (`UNIQUE`), `NomCaisse`.

---

## 3. Fact Tables

### `dbo.Fact_Ventes_Details` (29,746 rows; Grain = 1 commercial sales document line item)
- Keys: `VenteDetailKey` (PK), `DocumentItemId` (Unique), `DocumentId`, `DocumentNumber`, `TransactionId`, `DateKey`, `ClientKey`, `ProduitKey`, `TypeDocKey`, `ModePaiementKey`.
- Measures: `Quantite`, `PrixUnitaireHT`, `MontantBrutHT`, `TauxRemise`, `MontantRemise`, `MontantNetHT`, `TauxTVA`, `MontantTVA`, `MontantTTC`, `MargeBrute` (`NULL` when `PrixAchatHT IS NULL`).
- Integrity Flags: `StatutDocument` (`1`), `EstBLDejaFacture` (`1` for 861 consolidated delivery notes), `EstChiffreAffairesValide` (`1` for `FactureClient`, `VenteComptoir`, `AvoirClient`, `BonRetour` **and the `BonLivraison` not yet invoiced** (`EstBLDejaFacture = 0`); the `861` consolidated delivery notes stay excluded).

### `dbo.Fact_Reglements_Tresorerie` (10,280 rows; Grain = 1 Treasury payment movement)
- Keys: `ReglementKey` (PK), `TreasuryPaymentId` (Unique GUID), `SalePaymentId`, `DateKey`, `CaisseKey`, `ModePaiementKey`, `ClientKey`.
- Measures & Attributes: `Montant` (signed: `+` inflow, `-` outflow), `TypeOperation`, `SensFlux` (`Encaissement`/`Décaissement`), `EstAchat`, `EstOperationCaisse` (`1` if logged in `CaisseOperations`), `EstSupprime` (`1` if removed/cancelled), `DescriptionPaiement`, `ReferencePaiement`, `CreatedByUserId`, `TreasuryAuditFlag` (Power Query audit rule classification: `Annulé / Supprimé`, `Montant Élevé (>= 5 000)`, `Micro-mouvement (< 1)`, `Normal`).

### `dbo.Fact_Paiements` (10,899 rows; Grain = 1 payment record from `Payment.csv`)
- Keys: `PaiementKey` (PK), `PaymentId` (Unique), `DateKey`, `ClientKey`, `ModePaiementKey`.
- Measures & Attributes: `Montant`, `MontantUtilise`, `EstAchat`, `TypePaiement`, `EstDansTresorerie`, `EstSupprime`, `Description`, `Reference`.

---

## 4. DAX Measures Layer (`_Measures` Display Folders)

- **01. Revenue & Sales:** `Total Revenue`, `Total Revenue HT`, `Total Gross Sales HT`, `Total Discounts HT`, `Total VAT`, `Total Quantity Sold`, `Total Sales`, `Total Transactions`, `Average Transaction Value`, `Unbilled Deliveries TTC`, `Credit Notes TTC`, `Top 10 Document Revenue`, `Bottom 10 Document Revenue`.
- **02. Margin & Cost Coverage:** `Gross Margin (Cost-Covered)`, `Revenue HT (Cost-Covered)`, `Gross Margin %`, `Cost Coverage %`, `Below-Cost Lines`.
- **03. Time Intelligence:** `Previous Month Revenue`, `Previous Year Revenue`, `Month-over-Month Growth`, `Year-over-Year Growth`, `Revenue Growth %`, `Running Total`, `YTD Revenue`.
- **04. Collections & Payments:** `Total Payments`, `Total Supplier Payments`, `Financial Variance`, `Collection Rate %`.
- **05. Treasury & Cash Flow:** `Cash Inflows`, `Cash Outflows`, `Cash Outflows Signed`, `Net Cash Flow`, `Cumulative Net Cash Position`, `Total Treasury Transactions`, `All Treasury Records Count`, `Cash Register Share %`, `Largest Inflow`, `Largest Outflow`.
- **06. Customers & Geography:** `Total Customers`, `Identified Customers`, `Identified Customers Revenue`, `Avg Spending per Customer`, `Customer Frequency`, `Customer Contribution %`, `Top Customers Revenue`, `Top 10 Customer Concentration %`, `Top 10 Customer Revenue`, `Top 10 Customer Sales`.
- **07. Products & Pareto:** `Total Products Sold`, `Product Contribution %`, `Top Products Revenue`, `Bottom Products Revenue`, `Top 8 Product Revenue`, `Top 10 Product Revenue`, `Top 10 Product Qty`, `Bottom 10 Product Revenue`, `Active Family Revenue`, `Product Rank`, `Cumulative Family Revenue %`, `Cumulative Product Revenue %`.
- **08. Anomaly & Audit Rules:** `Flagged / Removed Treasury Count`, `High-Value Movements (>=5K)`, `Treasury Audit Flag`, `Treasury Flag Color`.
- **09. Dynamic Titles & Insights:** Dynamic page headers + `Executive Cash Flow Insight`.
