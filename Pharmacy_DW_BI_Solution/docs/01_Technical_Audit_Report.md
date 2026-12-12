# 01 — Technical Audit Report: Pharmacy Data Warehouse & SSIS Solution

**Date:** 2026-12-05  
**Audited Solution:** `C:\Users\balki\source\repos\Integration Services Project4\Integration Services Project4.sln`  
**Target SQL Server Instance / Database:** `BALKIS\MSSQLSERVER01` / `dw_nadine`  
**Source Data Locations:** `C:\DW\clean_data\` and `C:\Users\balki\Downloads\dataset_dw_prepare (2)\`

---

## 1. Executive Summary

The original Visual Studio SSIS project established a solid initial Star Schema foundation (`Dim_Date`, `Dim_Client`, `Dim_Produit`, `Dim_TypeDocument`, `Dim_ModePaiement`, `Dim_Caisse`, `Dim_Region`, `Fact_Ventes_Details`, `Fact_Reglements_Tresorerie`), along with HTML-cleaning helper `dbo.fn_EnleverHtml`. However, **the ETL pipeline was non-functional end-to-end**, resulting in **0 rows in both fact tables**, **massive duplication in dimensions and staging tables (3× to 48×)**, **missing client/payment-mode attribution**, and **critical double-counting risks** in revenue and treasury data.

---

## 2. Database State Before Remediation (`dw_nadine`)

| Layer | Table | Row Count | Distinct Key Count | Audit Finding |
|---|---|---:|---:|---|
| Fact | `dbo.Fact_Ventes_Details` | 0 | 0 | Empty; FK to `Dim_Date`, `Dim_Client`, `Dim_Produit`, `Dim_TypeDocument`. |
| Fact | `dbo.Fact_Reglements_Tresorerie` | 0 | 0 | Empty; FK to `Dim_Date`, `Dim_Caisse`, `Dim_ModePaiement`. |
| Dim | `dbo.Dim_Date` | 4,018 | 4,018 | Populated `2020-01-01` to `2030-12-31`; missing `-1` unknown row. |
| Dim | `dbo.Dim_Caisse` | 6 | 6 | Clean 6 physical cash registers; missing non-caisse (`0000...`) member. |
| Dim | `dbo.Dim_Client` | 4,558 | 94 | **~48× duplicated** (`93` clients + `N/A`); missing `RegionKey` FK. |
| Dim | `dbo.Dim_Produit` | 7,745 | 7,734 | Duplicated `N/A` and catalog rows; missing catalog/stock flags. |
| Dim | `dbo.Dim_TypeDocument` | 150 | 50 | **3× duplicated** (`TypeDocId`). |
| Dim | `dbo.Dim_ModePaiement` | 12 | 1 | **12× duplicated** (`ModePaiementId = 0`, `'Non spécifié'`); real payment modes missing. |
| Dim | `dbo.Dim_Region` | 1 | 1 | Only `-1` (`Inconnu`) existed; 58 cities in `stg_region` were never loaded. |
| Dim | `dbo.dim_document_type` | 1 | 1 | Redundant unused table alongside `Dim_TypeDocument`. |
| Staging | `stg_caisse_operations`, `stg_produits`, `stg_tresorerie_payments`, `stg_transactions`, `stg_payments`, `stg_payments_list`, `stg_transaction_payments` | 0 | 0 | Empty in `dbo`, blocking `sp_Load_Dimensions` and `sp_Load_Faits`. |
| Staging | `stg_documents`, `document_items`, `produitss`, `tax_operation`, `transaction_payments`, `stg_clients`, `stg_region` | 116–542,682 | — | Duplicated 2× to 38× because staging loads lacked `TRUNCATE TABLE`. |

---

## 3. Defects Identified in Original SSIS Packages

### 3.1 `0_Master.dtsx`
- Executed `2_Dimensions.dtsx` and `3_Faits.dtsx` **in parallel** after `1_Staging.dtsx` instead of sequentially (`Staging → Dimensions → Facts`).
- Placed `sql_vider_faits` inside `2_Dimensions.dtsx` and only cleared `Fact_Ventes_Details` (leaving `Fact_Reglements_Tresorerie` uncleared).

### 3.2 `1_Staging.dtsx`
- **No `TRUNCATE TABLE`** prior to Data Flow execution.
- **Miswired pipelines:**
  - `stg_caisse_operation` read `applicable_taxes_clean.csv` into `dbo.stg_applicable_taxes`.
  - `stg_tresorie` read `transaction_payments_clean.csv` into `dbo.transaction_payments`.
  - `stg_tax_operation` read `caisse_operations_clean.csv` into `dbo.tax_operation`.
  - `stg_products_price` read `products_clean.csv` into `dbo.produitss`.
- **`stg_documents_items` was disabled** (`Disabled="True"`).
- **Missing Data Flows:** `stg_documents`, `stg_transactions`, `stg_payments`, `stg_payments_list`, and `stg_tresorerie_payments` had no active pipelines.
- **Connection manager mismatches:** Pointed across 3 directories (`C:\DW\clean_data`, `dataset_dw_prepare`, `dataset_dw_prepare (1)/(2)`), lacked text qualifiers on quoted CSVs, and truncated columns (width `4` on `Documents`).
- **Lost columns in `*_clean.csv`:** `prepare_data.py` dropped columns >50% null, stripping `PaymentMode_Id` from `documents_clean.csv`, `payments_clean.csv`, and `payments_list_clean.csv`.

### 3.3 `2_Dimensions.dtsx`
- Contained zero Data Flow transformations (`Lookup`, `Derived Column`, `Conditional Split`); used raw `Execute SQL Task` blocks only.
- `sql_dim_produit` duplicated its `INSERT INTO Dim_Produit` block twice in the same SQL statement without `MERGE` or `NOT EXISTS`.
- `sql_dim_sim_modePaiement` executed `INSERT INTO Dim_ModePaiement (0, N'Non spécifié')` twice on every execution.
- `sql_dim_region` contained `USE dw_nadine; GO`, which fails inside SSIS OLE DB Execute SQL Tasks (`GO` is an SSMS batch separator, not T-SQL).

### 3.4 `3_Faits.dtsx` & `dbo.sp_Load_Faits`
- **Hardcoded `ClientKey = -1 / N'N/A'`** for 100% of sales instead of resolving `Documents.Transaction_Id → Transactions.Company_Id`.
- **Hardcoded `ModePaiementId = 0`** for 100% of treasury rows.
- **Revenue double-counting & document mixing:** Did not exclude `State = 0` drafts (`54`), quotes (`Proforma`/`CommandeClient`), supplier invoices (`893` `FactureFour`/`AvoirFour`), non-product HTML layout lines (`1,038` lines with `ProductStock_Id IS NULL` carrying phantom `39.2595` prices), or **`861` already-invoiced `BonLivraison` documents** (`321,583.15 HT` / `378,525.40 TTC`) consolidated inside `FactureClient`/`VenteComptoir`.
- **Per-unit vs line-total bug (`sp_Load_Faits`):** Used `SumPrixNetHt` (unit net price) as `MontantNetHT`, under-counting multi-quantity lines.
- **Treasury double-counting (`sp_Load_Faits`):** Inserted both `stg_caisse_operations` and `stg_tresorerie_payments`, whereas **100%** of `CaisseOperations` (`9,707` rows) map to `TresoreriePayments` (`10,280` rows) via `PaymentId = Id`.
- **Product matching bug (`sp_Load_Faits`):** Joined `Dim_Produit.CodeProduit` (GUID) to `document_items.ProductStock_Id` (INT), matching 0%.

---

## 4. Non-Destructive Preservation

All original tables in `dw_nadine` were backed up to the `[backup]` schema (`backup.*_20261205`) before remediation, and the original Visual Studio solution at `C:\Users\balki\source\repos\Integration Services Project4` was preserved completely untouched.
