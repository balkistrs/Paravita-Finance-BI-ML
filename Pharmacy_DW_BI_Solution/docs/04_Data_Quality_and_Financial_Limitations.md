# 04 — Data Quality Issues & Financial Limitations Register

**Project:** Pharmacy Data Warehouse & Financial BI (`dw_nadine`)  
**Coverage Window:** `2024-09-30` to `2025-04-30` (8 calendar months)

---

## 1. Data Quality Issues Detected & Remediated

| # | Issue | Observed Impact | Remediation Applied |
|---|---|---|---|
| 1 | **Delivery Note Consolidation Double-Counting** | `861` of `1,031` `BonLivraison` documents (`321,583.15 HT` / `378,525.40 TTC`) were already consolidated inside `FactureClient`/`VenteComptoir` (evidenced by `"Bon de livraison BLxxxx/24"` subheaders in `documentItemm.csv`). | Flagged `EstBLDejaFacture = 1` and `EstChiffreAffairesValide = 0` on consolidated BLs, preventing +35% revenue inflation. |
| 2 | **Non-Product HTML Layout Lines** | `1,038` lines in `documentItemm.csv` had `ProductStock_Id = NULL` (`&nbsp;` or `Bon de livraison` headers) while carrying placeholder unit/line prices (`39.2595`). | Filtered out via Conditional Split and logged to `dbo.ETL_Rejected_Records`. |
| 3 | **`SumPrixNetHt` Per-Unit vs Line-Total Ambiguity** | `SumPrixNetHt` in `documentItemm.csv` is the per-unit net price, not the line total (`sp_Load_Faits` previously under-counted multi-quantity lines). | Used `PrixTotalHt` / `PrixTotalTtc` adjusted by `TotalNetHt / TotalHt` on `131` documents with document-level global discounts. |
| 4 | **Caisse vs Treasury Overlap (100% Subset)** | 100% of `CaisseOperations` (`9,707` rows) map to `TresoreriePayments` (`10,280` rows) via `PaymentId = Id`. | Used `TresoreriePayments` as the single source of truth enriched with `CaisseOperations`, eliminating 2× cash inflow double-counting. |
| 5 | **Cancelled / Removed Treasury Discrepancies** | `112` rows in `TresoreriePayments` have `Removed = 1`, plus `4` additional rows in `CaisseOperations` have `CancelledAtUtc IS NOT NULL` while `Removed = 0` (`115` total `EstSupprime = 1` movements). | Flagged via `EstSupprime = 1`, excluded from active Net Cash Flow, and surfaced in Page 4's Treasury Audit table. |
| 6 | **Missing Clients in `Clients` CSV Export** | Only `26` of `82` active Sell `Company_Id`s appeared in `Clients___24112025081756__3_.csv` (accounting for `51.8%` of revenue). `Company_Id = 2` (`8,894` POS sales = `38.4%`) and `54` other IDs (`9.8%`) were missing. | Created `CL0002 Client Comptoir (Passager POS)` and numbered `Client Non Référencé #ID` stubs so 100% of sales map cleanly without collapsing into `N/A`. |
| 7 | **Non-Catalog Sold Products (14.5% of Lines)** | `14.5%` of valid sales lines (`~1,247` descriptions) were absent from `Produits` CSV (e.g., `AKTIV A-Z 30 COMPRIMES`, `NUK LIQUIDE VAISSELLE`). | Registered in `Dim_Produit` with `EstCatalogue = 0` and `PrixAchatHT = NULL` so product rankings stay accurate without inventing unit costs. |
| 8 | **Below-Catalog-Cost Sales Lines** | `4,972` of `21,068` cost-covered sales lines show negative catalog margin (`MargeBrute < 0`), primarily due to `20%` discounts or promotional pricing. | Highlighted via `[Below-Cost Lines]` KPI on Page 5 for commercial pricing review. |
| 9 | **Dropped `PaymentMode_Id` in Prepared CSVs** | `dataset_dw_prepare (2)` dropped `PaymentMode_Id` (>50% null) from `Documents`, `Payment`, and `PaymentsList`. | Sourced directly from raw `C:\DW\clean_data\*.csv` inside SSIS to preserve real payment methods (`Chèque`, `Carte Bancaire`, `Espèces`, `Crédit Client`, `Jetons`). |

---

## 2. Explicit Financial & Analytical Limitations

1. **No Accounting Profit & Loss (P&L) / Operating Expense Data:**
   - The source exports contain **no payroll, rent, utilities, depreciation, bank interest, or general overhead expenses**.
   - Therefore, **Operating Profit (EBIT) and Net Accounting Profit cannot be calculated** and are intentionally omitted rather than fabricated.
2. **Partial Catalog Cost Coverage (83.8% of Revenue HT):**
   - `Gross Margin (Cost-Covered)` (`42,721.25`) and `Gross Margin %` (`5.7%`) are calculated strictly on the `21,068` sales lines (`747,823.89 HT`) that have a catalog `PrixAchatHT`. They are NOT extrapolated across the `144,833.53 HT` of non-catalog items (`EstCatalogue = 0`).
3. **No Opening Cash Balance Prior to `2024-10-12`:**
   - Treasury & cash register logs start on `2024-10-12` (12 days after sales & payments started on `2024-09-30`), and no opening till/bank balance is provided. `Cumulative Net Cash Position` tracks cumulative net flows since `2024-10-12` rather than an absolute bank balance.
4. **8-Month Dataset Window (`2024-09-30` to `2025-04-30`):**
   - Year-over-Year (`SAMEPERIODLASTYEAR`) comparisons are blank because there is no prior-year (`2023–2024`) historical data. Month-over-Month (`DATEADD -1 MONTH`) is the primary period comparison.
5. **High `Non spécifié` Share in Payment Mode (`~94%` of Treasury Rows):**
   - `94%` of `Payment` and `TresoreriePayments` rows have `PaymentMode_Id = NULL` in the ERP export (`0 = Non spécifié`). Payment method breakdowns apply accurately to the `~6%` explicitly tagged movements.
6. **Transparent Anomaly Rules (Non-Accusatory):**
   - Page 4 flags movements where `EstSupprime = TRUE` (`115` rows) or `|Amount| >= 5,000` or `< 1` using deterministic audit rules for management review; these flags do **not** classify any transaction as fraudulent.
