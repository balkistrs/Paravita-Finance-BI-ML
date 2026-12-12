from datetime import datetime, date
from decimal import Decimal
import pyodbc
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from shop.models import ProductFamily, Product, Customer, Order, OrderItem
from finance.models import MonthlySnapshot, TreasuryMovement, PaymentRecord

FAMILY_COLORS = [
    '#059669', '#2563EB', '#0891B2', '#D97706', '#4F46E5',
    '#E11D48', '#10B981', '#0284C7', '#7C3AED', '#EA580C',
]


def parse_datekey(dk):
    if not dk or int(dk) <= 0:
        return date(2024, 10, 1)
    s = str(int(dk))
    return datetime.strptime(s, '%Y%m%d').date()


class Command(BaseCommand):
    help = "Synchronise les donnees de SQL Server dw_nadine vers le portail Django PharmaFlow."

    def handle(self, *args, **options):
        conn_str = (
            "Driver={ODBC Driver 17 for SQL Server};"
            f"Server={settings.DW_SQL_SERVER};"
            f"Database={settings.DW_SQL_DATABASE};"
            "Trusted_Connection=yes;"
            "TrustServerCertificate=yes;"
        )
        self.stdout.write(f"Connexion a {settings.DW_SQL_SERVER} / {settings.DW_SQL_DATABASE}...")
        conn = pyodbc.connect(conn_str)
        cur = conn.cursor()

        with transaction.atomic():
            # Preserve any user-created WEB_ECOMMERCE / MANUEL records on re-sync
            TreasuryMovement.objects.filter(source='DW_IMPORT').delete()
            PaymentRecord.objects.filter(source='DW_IMPORT').delete()
            MonthlySnapshot.objects.all().delete()
            Order.objects.filter(source='DW_IMPORT').delete()

            # 1. Product Families & Products
            self.stdout.write("Importation des familles et des produits...")
            cur.execute("""
                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(p.Famille)), ''), 'Inconnu') AS Famille,
                    COUNT(DISTINCT p.ProduitKey) AS SkuCnt,
                    COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.Quantite ELSE 0 END), 0) AS Qty,
                    COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.MontantTTC ELSE 0 END), 0) AS RevTTC
                FROM dbo.Dim_Produit p
                LEFT JOIN dbo.Fact_Ventes_Details f ON f.ProduitKey = p.ProduitKey
                GROUP BY COALESCE(NULLIF(LTRIM(RTRIM(p.Famille)), ''), 'Inconnu')
                ORDER BY RevTTC DESC
            """)
            fam_map = {}
            used_slugs = set()
            for idx, (fname, sku_cnt, qty, rev_ttc) in enumerate(cur.fetchall()):
                base_slug = slugify(fname) or f"fam-{idx}"
                slug = base_slug
                n = 1
                while slug in used_slugs:
                    n += 1
                    slug = f"{base_slug}-{n}"
                used_slugs.add(slug)
                fam, _ = ProductFamily.objects.update_or_create(
                    name=fname,
                    defaults={
                        'slug': slug,
                        'accent_color': FAMILY_COLORS[idx % len(FAMILY_COLORS)],
                        'sku_count': int(sku_cnt or 0),
                        'historical_qty': Decimal(str(round(float(qty or 0), 2))),
                        'historical_revenue_ttc': Decimal(str(round(float(rev_ttc or 0), 2))),
                    }
                )
                fam_map[fname] = fam

            cur.execute("""
                SELECT
                    p.ProduitKey,
                    p.CodeProduit,
                    p.Designation,
                    COALESCE(NULLIF(LTRIM(RTRIM(p.Famille)), ''), 'Inconnu') AS Famille,
                    COALESCE(NULLIF(LTRIM(RTRIM(p.Marque)), ''), 'Générique') AS Marque,
                    p.PrixAchatHT,
                    COALESCE(p.PrixVenteHT, 0),
                    COALESCE(p.TauxTVA, 19),
                    COALESCE(p.PrixVenteTTC, 0),
                    COALESCE(NULLIF(LTRIM(RTRIM(p.Unite)), ''), 'Unité'),
                    p.EstCatalogue,
                    COALESCE(p.QuantiteStock, 0),
                    COALESCE(p.QuantiteAlerte, 5),
                    COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.Quantite ELSE 0 END), 0) AS SoldQty,
                    COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.MontantTTC ELSE 0 END), 0) AS SoldTTC,
                    COALESCE(MAX(CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.PrixUnitaireHT END), 0) AS LastUnitHT
                FROM dbo.Dim_Produit p
                LEFT JOIN dbo.Fact_Ventes_Details f ON f.ProduitKey = p.ProduitKey
                GROUP BY
                    p.ProduitKey, p.CodeProduit, p.Designation, p.Famille, p.Marque,
                    p.PrixAchatHT, p.PrixVenteHT, p.TauxTVA, p.PrixVenteTTC, p.Unite,
                    p.EstCatalogue, p.QuantiteStock, p.QuantiteAlerte
            """)
            existing_prods = {p.code: p for p in Product.objects.all()}
            to_create, to_update = [], []
            for idx, row in enumerate(cur.fetchall()):
                (pk, code, desig, fname, brand, pa, pv_ht, tva, pv_ttc, unite, est_cat, qstk, qal, sqty, sttc, last_ht) = row
                eff_ht = Decimal(str(round(float(pv_ht or 0), 3)))
                if eff_ht <= 0 and last_ht and float(last_ht) > 0:
                    eff_ht = Decimal(str(round(float(last_ht), 3)))
                eff_tva = Decimal(str(round(float(tva or 19), 2)))
                eff_ttc = Decimal(str(round(float(pv_ttc or 0), 3)))
                if eff_ttc <= 0 and eff_ht > 0:
                    eff_ttc = round(eff_ht * (Decimal('1') + eff_tva / Decimal('100')), 3)
                fields = dict(
                    dw_product_key=int(pk),
                    designation=(desig or 'N/A')[:255],
                    family=fam_map.get(fname, fam_map['Inconnu']),
                    brand=(brand or 'Générique')[:120],
                    prix_achat_ht=Decimal(str(round(float(pa), 3))) if pa is not None else None,
                    prix_vente_ht=eff_ht,
                    taux_tva=eff_tva,
                    prix_vente_ttc=eff_ttc,
                    unite=(unite or 'Unité')[:40],
                    est_catalogue=bool(est_cat),
                    quantite_stock=Decimal(str(round(float(qstk or 0), 2))),
                    quantite_alerte=Decimal(str(round(float(qal or 5), 2))),
                    total_sold_qty=Decimal(str(round(float(sqty or 0), 2))),
                    total_sold_ttc=Decimal(str(round(float(sttc or 0), 2))),
                    is_featured=(float(sttc or 0) >= 4000 and bool(est_cat)),
                )
                if code in existing_prods:
                    obj = existing_prods[code]
                    for k, v in fields.items():
                        setattr(obj, k, v)
                    to_update.append(obj)
                else:
                    to_create.append(Product(code=code, **fields))
            if to_create:
                Product.objects.bulk_create(to_create, batch_size=500)
            if to_update:
                Product.objects.bulk_update(
                    to_update,
                    ['dw_product_key', 'designation', 'family', 'brand', 'prix_achat_ht',
                     'prix_vente_ht', 'taux_tva', 'prix_vente_ttc', 'unite', 'est_catalogue',
                     'quantite_stock', 'quantite_alerte', 'total_sold_qty', 'total_sold_ttc', 'is_featured'],
                    batch_size=500,
                )
            prod_by_key = {p.dw_product_key: p for p in Product.objects.all() if p.dw_product_key is not None}
            self.stdout.write(f"  -> {len(prod_by_key)} produits synchronises.")

            # 2. Customers & French Geography
            self.stdout.write("Importation des clients & geographie...")
            cur.execute("""
                SELECT
                    c.ClientKey, c.CodeClient, c.NomClient,
                    COALESCE(r.Ville, c.Ville, 'Inconnu') AS Ville,
                    COALESCE(r.Region, 'Inconnu') AS Region,
                    COALESCE(r.Pays, c.Pays, 'France') AS Pays,
                    r.Latitude, r.Longitude,
                    COALESCE(c.SegmentClient, 'Particulier'),
                    c.EstClientIdentifie,
                    COALESCE(c.SoldeActuel, 0),
                    COALESCE(c.Email, ''),
                    COUNT(DISTINCT CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.DocumentId END) AS NbDocs,
                    COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide = 1 THEN f.MontantTTC ELSE 0 END), 0) AS RevTTC
                FROM dbo.Dim_Client c
                LEFT JOIN dbo.Dim_Region r ON r.RegionKey = c.RegionKey
                LEFT JOIN dbo.Fact_Ventes_Details f ON f.ClientKey = c.ClientKey
                GROUP BY
                    c.ClientKey, c.CodeClient, c.NomClient, r.Ville, c.Ville, r.Region, r.Pays, c.Pays,
                    r.Latitude, r.Longitude, c.SegmentClient, c.EstClientIdentifie, c.SoldeActuel, c.Email
            """)
            cust_by_key = {}
            for row in cur.fetchall():
                (ck, code, nom, ville, region, pays, lat, lon, seg, est_id, solde, email, nb_docs, rev_ttc) = row
                cust, _ = Customer.objects.update_or_create(
                    code_client=code,
                    defaults={
                        'dw_client_key': int(ck),
                        'nom_client': (nom or 'N/A')[:200],
                        'ville': (ville or 'Inconnu')[:120],
                        'region': (region or 'Inconnu')[:120],
                        'pays': (pays or 'France')[:80],
                        'latitude': Decimal(str(lat)) if lat and float(lat) != 0 else None,
                        'longitude': Decimal(str(lon)) if lon and float(lon) != 0 else None,
                        'segment_client': (seg or 'Particulier')[:80],
                        'est_identifie': bool(est_id),
                        'solde_actuel': Decimal(str(round(float(solde or 0), 3))),
                        'email': (email or '')[:254],
                        'historical_orders': int(nb_docs or 0),
                        'historical_revenue_ttc': Decimal(str(round(float(rev_ttc or 0), 2))),
                    }
                )
                cust_by_key[int(ck)] = cust
            self.stdout.write(f"  -> {len(cust_by_key)} clients synchronises.")

            # 3. Monthly Financial Snapshots
            self.stdout.write("Importation des agregats mensuels...")
            cur.execute("""
                WITH V AS (
                    SELECT d.AnneeMois,
                        COUNT(DISTINCT CASE WHEN f.EstChiffreAffairesValide=1 THEN f.DocumentId END) AS SalesCnt,
                        COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide=1 THEN f.MontantTTC ELSE 0 END), 0) AS RevTTC,
                        COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide=1 THEN f.MontantNetHT ELSE 0 END), 0) AS RevHT,
                        COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide=1 AND f.MargeBrute IS NOT NULL THEN f.MargeBrute ELSE 0 END), 0) AS MarginCov,
                        COALESCE(SUM(CASE WHEN f.EstChiffreAffairesValide=1 AND f.MargeBrute IS NOT NULL THEN f.MontantNetHT ELSE 0 END), 0) AS RevHTCov,
                        SUM(CASE WHEN f.EstChiffreAffairesValide=1 AND f.MargeBrute < 0 THEN 1 ELSE 0 END) AS BelowCost
                    FROM dbo.Fact_Ventes_Details f
                    JOIN dbo.Dim_Date d ON d.DateKey = f.DateKey
                    GROUP BY d.AnneeMois
                ),
                P AS (
                    SELECT d.AnneeMois,
                        COALESCE(SUM(CASE WHEN p.EstAchat=0 AND p.EstSupprime=0 THEN p.Montant ELSE 0 END), 0) AS CollPay
                    FROM dbo.Fact_Paiements p
                    JOIN dbo.Dim_Date d ON d.DateKey = p.DateKey
                    GROUP BY d.AnneeMois
                ),
                T AS (
                    SELECT d.AnneeMois,
                        COALESCE(SUM(CASE WHEN t.EstAchat=0 AND t.EstSupprime=0 AND t.Montant>0 THEN t.Montant ELSE 0 END), 0) AS Inflows,
                        COALESCE(ABS(SUM(CASE WHEN t.EstAchat=1 AND t.EstSupprime=0 THEN t.Montant ELSE 0 END)), 0) AS Outflows
                    FROM dbo.Fact_Reglements_Tresorerie t
                    JOIN dbo.Dim_Date d ON d.DateKey = t.DateKey
                    GROUP BY d.AnneeMois
                ),
                M AS (
                    SELECT AnneeMois FROM V UNION SELECT AnneeMois FROM P UNION SELECT AnneeMois FROM T
                )
                SELECT M.AnneeMois,
                    COALESCE(V.RevTTC,0), COALESCE(V.RevHT,0), COALESCE(P.CollPay,0),
                    COALESCE(T.Inflows,0), COALESCE(T.Outflows,0),
                    COALESCE(V.MarginCov,0), COALESCE(V.RevHTCov,0),
                    COALESCE(V.SalesCnt,0), COALESCE(V.BelowCost,0)
                FROM M
                LEFT JOIN V ON V.AnneeMois = M.AnneeMois
                LEFT JOIN P ON P.AnneeMois = M.AnneeMois
                LEFT JOIN T ON T.AnneeMois = M.AnneeMois
                WHERE M.AnneeMois IS NOT NULL AND M.AnneeMois >= '2024-09'
                ORDER BY M.AnneeMois
            """)
            snaps = []
            for r in cur.fetchall():
                snaps.append(MonthlySnapshot(
                    annee_mois=r[0],
                    revenue_ttc=Decimal(str(round(float(r[1]), 2))),
                    revenue_ht=Decimal(str(round(float(r[2]), 2))),
                    collected_payments=Decimal(str(round(float(r[3]), 2))),
                    cash_inflows=Decimal(str(round(float(r[4]), 2))),
                    cash_outflows=Decimal(str(round(float(r[5]), 2))),
                    gross_margin_covered=Decimal(str(round(float(r[6]), 2))),
                    revenue_ht_covered=Decimal(str(round(float(r[7]), 2))),
                    sales_count=int(r[8]),
                    below_cost_lines=int(r[9]),
                ))
            MonthlySnapshot.objects.bulk_create(snaps)

            # 4. All 10,280 Treasury Movements (exact Power BI match)
            self.stdout.write("Importation des mouvements de tresorerie (10 280 lignes)...")
            cur.execute("""
                SELECT
                    t.TreasuryPaymentId, t.DateKey, COALESCE(c.NomCaisse, 'Hors Caisse'),
                    COALESCE(mp.NomMode, 'Non spécifié'), t.ClientKey,
                    t.Montant, t.TypeOperation, t.SensFlux,
                    t.EstAchat, t.EstOperationCaisse, t.EstSupprime,
                    COALESCE(t.DescriptionPaiement, ''), COALESCE(t.ReferencePaiement, '')
                FROM dbo.Fact_Reglements_Tresorerie t
                LEFT JOIN dbo.Dim_Caisse c ON c.CaisseKey = t.CaisseKey
                LEFT JOIN dbo.Dim_ModePaiement mp ON mp.ModePaiementKey = t.ModePaiementKey
            """)
            t_objs = []
            for r in cur.fetchall():
                amt = Decimal(str(round(float(r[5]), 2)))
                est_del = bool(r[10])
                t_objs.append(TreasuryMovement(
                    treasury_payment_id=str(r[0]),
                    movement_date=parse_datekey(r[1]),
                    caisse_name=(r[2] or 'Hors Caisse')[:80],
                    payment_mode=(r[3] or 'Non spécifié')[:60],
                    customer=cust_by_key.get(int(r[4])) if r[4] else None,
                    montant=amt,
                    type_operation=(r[6] or 'Vente (Encaissement)')[:60],
                    sens_flux=(r[7] or 'Encaissement')[:30],
                    est_achat=bool(r[8]),
                    est_operation_caisse=bool(r[9]),
                    est_supprime=est_del,
                    audit_flag=TreasuryMovement.compute_audit_flag(est_del, amt),
                    description=(r[11] or '')[:255],
                    reference=(r[12] or '')[:120],
                    source='DW_IMPORT',
                ))
            TreasuryMovement.objects.bulk_create(t_objs, batch_size=1000)

            # 5. All 10,899 Payment Records
            self.stdout.write("Importation des paiements...")
            cur.execute("""
                SELECT
                    p.PaymentId, p.DateKey, p.ClientKey,
                    COALESCE(mp.NomMode, 'Non spécifié'),
                    p.Montant, COALESCE(p.MontantUtilise, 0),
                    p.EstAchat, p.TypePaiement, p.EstDansTresorerie, p.EstSupprime,
                    COALESCE(p.Reference, '')
                FROM dbo.Fact_Paiements p
                LEFT JOIN dbo.Dim_ModePaiement mp ON mp.ModePaiementKey = p.ModePaiementKey
            """)
            p_objs = []
            for r in cur.fetchall():
                p_objs.append(PaymentRecord(
                    payment_id=f"DW-{r[0]}",
                    payment_date=parse_datekey(r[1]),
                    customer=cust_by_key.get(int(r[2])) if r[2] else None,
                    payment_mode=(r[3] or 'Non spécifié')[:60],
                    montant=Decimal(str(round(float(r[4]), 2))),
                    montant_utilise=Decimal(str(round(float(r[5]), 2))),
                    est_achat=bool(r[6]),
                    type_paiement=(r[7] or 'Encaissement Client')[:60],
                    est_dans_tresorerie=bool(r[8]),
                    est_supprime=bool(r[9]),
                    reference=(r[10] or '')[:120],
                    source='DW_IMPORT',
                ))
            PaymentRecord.objects.bulk_create(p_objs, batch_size=1000)

            # 6. Top 120 Recent & Largest Valid Commercial Documents
            self.stdout.write("Importation d'un echantillon des 120 principaux documents commerciaux...")
            cur.execute("""
                WITH DocAgg AS (
                    SELECT TOP 120
                        f.DocumentNumber, MAX(f.DocumentId) AS DocumentId,
                        MAX(f.DateKey) AS DateKey, MAX(f.ClientKey) AS ClientKey,
                        MAX(td.NomType) AS NomType, MAX(mp.NomMode) AS NomMode,
                        SUM(f.MontantBrutHT) AS BrutHT, SUM(f.MontantRemise) AS RemHT,
                        SUM(f.MontantNetHT) AS NetHT, SUM(f.MontantTVA) AS TVA,
                        SUM(f.MontantTTC) AS TTC, SUM(f.MargeBrute) AS Marge
                    FROM dbo.Fact_Ventes_Details f
                    JOIN dbo.Dim_TypeDocument td ON td.TypeDocKey = f.TypeDocKey
                    LEFT JOIN dbo.Dim_ModePaiement mp ON mp.ModePaiementKey = f.ModePaiementKey
                    WHERE f.EstChiffreAffairesValide = 1
                    GROUP BY f.DocumentNumber
                    ORDER BY SUM(f.MontantTTC) DESC
                )
                SELECT * FROM DocAgg
            """)
            doc_map = {}
            for r in cur.fetchall():
                d_dt = timezone.make_aware(datetime.combine(parse_datekey(r[2]), datetime.min.time()))
                ord_obj = Order.objects.create(
                    order_number=r[0],
                    dw_document_id=str(r[1]),
                    customer=cust_by_key.get(int(r[3]), list(cust_by_key.values())[0]),
                    doc_type='VenteComptoir' if r[4] == 'VenteComptoir' else 'FactureClient',
                    payment_mode=(r[5] or 'Non spécifié')[:40],
                    caisse_name='Caisse 3' if r[4] == 'VenteComptoir' else 'Hors Caisse',
                    order_date=d_dt,
                    montant_brut_ht=Decimal(str(round(float(r[6] or 0), 2))),
                    montant_remise=Decimal(str(round(float(r[7] or 0), 2))),
                    montant_net_ht=Decimal(str(round(float(r[8] or 0), 2))),
                    montant_tva=Decimal(str(round(float(r[9] or 0), 2))),
                    montant_ttc=Decimal(str(round(float(r[10] or 0), 2))),
                    marge_brute_catalog=Decimal(str(round(float(r[11]), 2))) if r[11] is not None else None,
                    status='PAYE',
                    source='DW_IMPORT',
                )
                doc_map[r[0]] = ord_obj

            if doc_map:
                nums = ",".join("'" + k.replace("'", "''") + "'" for k in doc_map.keys())
                cur.execute(f"""
                    SELECT f.DocumentNumber, f.ProduitKey, p.Designation, f.Quantite,
                           f.PrixUnitaireHT, p.PrixAchatHT, f.TauxTVA, f.TauxRemise,
                           f.MontantBrutHT, f.MontantRemise, f.MontantNetHT, f.MontantTVA,
                           f.MontantTTC, f.MargeBrute
                    FROM dbo.Fact_Ventes_Details f
                    JOIN dbo.Dim_Produit p ON p.ProduitKey = f.ProduitKey
                    WHERE f.DocumentNumber IN ({nums})
                """)
                oi_objs = []
                for r in cur.fetchall():
                    pr = prod_by_key.get(int(r[1]))
                    if not pr:
                        continue
                    oi_objs.append(OrderItem(
                        order=doc_map[r[0]],
                        product=pr,
                        designation_snapshot=(r[2] or pr.designation)[:255],
                        quantite=Decimal(str(round(float(r[3] or 1), 2))),
                        prix_unitaire_ht=Decimal(str(round(float(r[4] or 0), 3))),
                        prix_achat_ht=Decimal(str(round(float(r[5]), 3))) if r[5] is not None else None,
                        taux_tva=Decimal(str(round(float(r[6] or 0), 2))),
                        taux_remise=Decimal(str(round(float(r[7] or 0), 2))),
                        montant_brut_ht=Decimal(str(round(float(r[8] or 0), 2))),
                        montant_remise=Decimal(str(round(float(r[9] or 0), 2))),
                        montant_net_ht=Decimal(str(round(float(r[10] or 0), 2))),
                        montant_tva=Decimal(str(round(float(r[11] or 0), 2))),
                        montant_ttc=Decimal(str(round(float(r[12] or 0), 2))),
                        marge_brute=Decimal(str(round(float(r[13]), 2))) if r[13] is not None else None,
                    ))
                OrderItem.objects.bulk_create(oi_objs, batch_size=500)

        conn.close()
        self.stdout.write(self.style.SUCCESS("Synchronisation DW dw_nadine -> Django terminee avec succes !"))
