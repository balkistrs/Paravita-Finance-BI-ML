import csv
from decimal import Decimal
import json
import uuid
from pathlib import Path
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Count, F, ProtectedError, Q, Sum, When
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from shop.models import Customer, Order, OrderItem, Product, ProductFamily
from shop.permissions import manager_required
from shop.views import CITY_COORDS
from .models import MonthlySnapshot, PaymentRecord, TreasuryMovement
from .ml_risk import build_invoice_failure_audit, get_financial_risk_report, predict_treasury_risk
from .bi_code_registry import get_chart_python_bundle
from .powerbi_renderer import render_bi_svg


def _bi_db_signature() -> str:
    cust_agg = Customer.objects.aggregate(c=Count('id'), r=Sum('historical_revenue_ttc'))
    prod_agg = Product.objects.aggregate(c=Count('id'), r=Sum('total_sold_ttc'))
    ord_agg = Order.objects.aggregate(c=Count('id'), r=Sum('montant_ttc'))
    tr_agg = TreasuryMovement.objects.aggregate(
        c=Count('id'),
        r=Sum('montant'),
        sup=Count('id', filter=Q(est_supprime=True)),
    )
    return (
        f"{cust_agg['c']}-{float(cust_agg['r'] or 0):.2f}-"
        f"{prod_agg['c']}-{float(prod_agg['r'] or 0):.2f}-"
        f"{ord_agg['c']}-{float(ord_agg['r'] or 0):.2f}-"
        f"{tr_agg['c']}-{tr_agg['sup']}-{float(tr_agg['r'] or 0):.2f}"
    )


def _compute_financial_kpis():
    # Historical DW aggregates from MonthlySnapshot + live WEB_ECOMMERCE / MANUEL additions
    snaps = list(MonthlySnapshot.objects.all())
    month_map = {
        s.annee_mois: {
            'month': s.annee_mois,
            'revenue_ttc': float(s.revenue_ttc),
            'revenue_ht': float(s.revenue_ht),
            'payments': float(s.collected_payments),
            'inflows': float(s.cash_inflows),
            'outflows': float(s.cash_outflows),
            'margin_cov': float(s.gross_margin_covered),
            'rev_ht_cov': float(s.revenue_ht_covered),
            'below_cost': s.below_cost_lines,
        }
        for s in snaps
    }

    web_orders = Order.objects.filter(source='WEB_ECOMMERCE', est_chiffre_affaires_valide=True)
    for o in web_orders:
        ym = o.order_date.strftime('%Y-%m')
        if ym not in month_map:
            month_map[ym] = {
                'month': ym, 'revenue_ttc': 0.0, 'revenue_ht': 0.0,
                'payments': 0.0, 'inflows': 0.0, 'outflows': 0.0,
                'margin_cov': 0.0, 'rev_ht_cov': 0.0, 'below_cost': 0,
            }
        month_map[ym]['revenue_ttc'] += float(o.montant_ttc)
        month_map[ym]['revenue_ht'] += float(o.montant_net_ht)
        if o.marge_brute_catalog is not None:
            month_map[ym]['margin_cov'] += float(o.marge_brute_catalog)
            month_map[ym]['rev_ht_cov'] += float(o.montant_net_ht)

    for p in PaymentRecord.objects.filter(source='WEB_ECOMMERCE', est_achat=False, est_supprime=False):
        ym = p.payment_date.strftime('%Y-%m')
        if ym in month_map:
            month_map[ym]['payments'] += float(p.montant)

    for t in TreasuryMovement.objects.filter(source__in=['WEB_ECOMMERCE', 'MANUEL'], est_supprime=False):
        ym = t.movement_date.strftime('%Y-%m')
        if ym not in month_map:
            month_map[ym] = {
                'month': ym, 'revenue_ttc': 0.0, 'revenue_ht': 0.0,
                'payments': 0.0, 'inflows': 0.0, 'outflows': 0.0,
                'margin_cov': 0.0, 'rev_ht_cov': 0.0, 'below_cost': 0,
            }
        if not t.est_achat and t.montant > 0:
            month_map[ym]['inflows'] += float(t.montant)
        elif t.est_achat:
            month_map[ym]['outflows'] += abs(float(t.montant))

    months_sorted = [month_map[k] for k in sorted(month_map.keys())]
    cum_cash = 0.0
    for m in months_sorted:
        m['net_cash'] = round(m['inflows'] - m['outflows'], 2)
        cum_cash += m['net_cash']
        m['cum_cash'] = round(cum_cash, 2)
        m['collection_rate'] = round((m['payments'] / m['revenue_ttc'] * 100.0) if m['revenue_ttc'] else 0.0, 1)

    total_rev_ttc = sum(m['revenue_ttc'] for m in months_sorted)
    total_rev_ht = sum(m['revenue_ht'] for m in months_sorted)
    total_payments = sum(m['payments'] for m in months_sorted)
    total_inflows = sum(m['inflows'] for m in months_sorted)
    total_outflows = sum(m['outflows'] for m in months_sorted)
    net_cash_flow = total_inflows - total_outflows
    margin_cov = sum(m['margin_cov'] for m in months_sorted)
    rev_ht_cov = sum(m['rev_ht_cov'] for m in months_sorted)

    collection_rate = (total_payments / total_rev_ttc * 100.0) if total_rev_ttc else 0.0
    margin_pct = (margin_cov / rev_ht_cov * 100.0) if rev_ht_cov else 0.0
    cost_coverage_pct = (rev_ht_cov / total_rev_ht * 100.0) if total_rev_ht else 0.0

    # Family breakdown from Product live stats
    families = list(
        ProductFamily.objects.annotate(
            live_rev=Sum('products__total_sold_ttc')
        ).order_by('-live_rev')
    )
    fam_data = [
        {
            'name': f.name,
            'rev': float(f.live_rev or 0),
            'color': f.accent_color,
        }
        for f in families if float(f.live_rev or 0) > 0
    ]

    # Geo cities
    city_rows = list(
        Customer.objects.filter(est_identifie=True)
        .exclude(ville='Inconnu')
        .values('ville', 'region', 'latitude', 'longitude')
        .annotate(
            clients=Count('id'),
            orders=Sum('historical_orders'),
            rev_ttc=Sum('historical_revenue_ttc'),
        )
        .order_by('-rev_ttc')
    )
    geo_points = [
        {
            'ville': c['ville'],
            'region': c['region'],
            'lat': float(c['latitude'] or 46.6),
            'lon': float(c['longitude'] or 2.2),
            'clients': c['clients'],
            'orders': c['orders'] or 0,
            'rev_ttc': float(c['rev_ttc'] or 0),
        }
        for c in city_rows if c['latitude'] and c['longitude']
    ]

    audit_counts = dict(
        TreasuryMovement.objects.values_list('audit_flag').annotate(cnt=Count('id'))
    )
    flagged_total = sum(v for k, v in audit_counts.items() if k != 'Normal')

    # Live Top Products (updates immediately on every new Order)
    top_prods_qs = list(
        Product.objects.filter(total_sold_ttc__gt=0)
        .order_by('-total_sold_ttc')
        .values('designation', 'total_sold_ttc', 'total_sold_qty')[:10]
    )
    top_products_data = [
        {'name': p['designation'], 'rev': float(p['total_sold_ttc'] or 0), 'qty': float(p['total_sold_qty'] or 0)}
        for p in top_prods_qs
    ]

    # Live Top Customers & Segments (updates on new customer/order)
    top_cust_qs = list(
        Customer.objects.filter(historical_revenue_ttc__gt=0)
        .order_by('-historical_revenue_ttc')
        .values('nom_client', 'ville', 'historical_revenue_ttc', 'historical_orders')[:10]
    )
    top_customers_data = [
        {'name': c['nom_client'], 'ville': c['ville'], 'rev': float(c['historical_revenue_ttc'] or 0), 'orders': c['historical_orders']}
        for c in top_cust_qs
    ]
    seg_rows = list(
        Customer.objects.values('segment_client')
        .annotate(rev=Sum('historical_revenue_ttc'), cnt=Count('id'))
        .order_by('-rev')
    )
    segments_data = [
        {'name': s['segment_client'] or 'Autre', 'rev': float(s['rev'] or 0), 'count': s['cnt']}
        for s in seg_rows if float(s['rev'] or 0) > 0
    ]

    # Live Treasury by Caisse & Payment Mode
    caisse_rows = list(
        TreasuryMovement.objects.filter(est_supprime=False)
        .values('caisse_name')
        .annotate(
            inflows=Sum(Case(When(est_achat=False, montant__gt=0, then='montant'), default=Decimal('0.00'))),
            outflows=Sum(Case(When(est_achat=True, then='montant'), default=Decimal('0.00'))),
        )
        .order_by('-inflows')
    )
    caisse_io_data = [
        {'caisse': c['caisse_name'], 'inflows': float(c['inflows'] or 0), 'outflows': abs(float(c['outflows'] or 0))}
        for c in caisse_rows
    ]
    mode_rows = list(
        TreasuryMovement.objects.filter(est_supprime=False, est_achat=False, montant__gt=0)
        .values('payment_mode')
        .annotate(total=Sum('montant'))
        .order_by('-total')
    )
    payment_modes_data = [
        {'mode': m['payment_mode'], 'total': float(m['total'] or 0)}
        for m in mode_rows
    ]

    # Live Order Doc Types
    doc_rows = list(
        Order.objects.values('doc_type')
        .annotate(cnt=Count('id'), rev=Sum('montant_ttc'))
        .order_by('-cnt')
    )
    doc_types_data = [
        {'doc_type': d['doc_type'], 'count': d['cnt'], 'rev': float(d['rev'] or 0)}
        for d in doc_rows
    ]

    # Cumulative Pareto Families
    tot_fam_rev = sum(f['rev'] for f in fam_data) or 1.0
    cum_f = 0.0
    for f in fam_data:
        cum_f += f['rev']
        f['cum_pct'] = round((cum_f / tot_fam_rev) * 100.0, 1)

    # Indicateurs CFO situation actuelle (dernier mois actif, panier moyen, clients actifs, meilleur produit/famille)
    active_months = [m for m in months_sorted if m['revenue_ttc'] >= 15000.0] or months_sorted
    latest_month = active_months[-1] if active_months else {'month': '—', 'revenue_ttc': 0.0, 'payments': 0.0}
    prev_month = active_months[-2] if len(active_months) >= 2 else {'month': '—', 'revenue_ttc': 0.0}
    mom_delta_pct = round(
        ((latest_month['revenue_ttc'] - prev_month['revenue_ttc']) / prev_month['revenue_ttc'] * 100.0)
        if prev_month.get('revenue_ttc') else 0.0,
        1,
    )
    active_customers_count = Customer.objects.filter(historical_revenue_ttc__gt=0).count()
    hist_orders_sum = Customer.objects.aggregate(s=Sum('historical_orders'))['s'] or 0
    web_orders_count = Order.objects.filter(source='WEB_ECOMMERCE', est_chiffre_affaires_valide=True).count()
    total_sales_count = int(hist_orders_sum) + int(web_orders_count)
    avg_basket_ttc = round((total_rev_ttc / total_sales_count) if total_sales_count else 0.0, 2)

    return {
        'total_rev_ttc': total_rev_ttc,
        'total_rev_ht': total_rev_ht,
        'total_payments': total_payments,
        'uncollected_balance': round(max(0.0, total_rev_ttc - total_payments), 2),
        'collection_rate': round(collection_rate, 1),
        'financial_variance': total_payments - total_rev_ttc,
        'total_inflows': total_inflows,
        'total_outflows': total_outflows,
        'net_cash_flow': net_cash_flow,
        'margin_cov': margin_cov,
        'margin_pct': round(margin_pct, 1),
        'cost_coverage_pct': round(cost_coverage_pct, 1),
        'latest_month': latest_month,
        'prev_month': prev_month,
        'mom_delta_pct': mom_delta_pct,
        'total_sales_count': total_sales_count,
        'avg_basket_ttc': avg_basket_ttc,
        'active_customers_count': active_customers_count,
        'best_family': fam_data[0] if fam_data else {'name': '—', 'rev': 0.0},
        'best_product': top_products_data[0] if top_products_data else {'name': '—', 'rev': 0.0},
        'below_cost_lines': sum(m['below_cost'] for m in months_sorted),
        'flagged_total': flagged_total,
        'audit_counts': audit_counts,
        'months': months_sorted,
        'families': fam_data,
        'geo_points': geo_points,
        'top_products': top_products_data,
        'top_customers': top_customers_data,
        'segments': segments_data,
        'caisse_io': caisse_io_data,
        'payment_modes': payment_modes_data,
        'doc_types': doc_types_data,
    }


@manager_required
def cockpit(request):
    kpis = _compute_financial_kpis()
    top_customers = Customer.objects.order_by('-historical_revenue_ttc')[:8]
    top_products = Product.objects.select_related('family').filter(total_sold_ttc__gt=0).order_by('-total_sold_ttc')[:8]
    recent_web_orders = Order.objects.select_related('customer').filter(source='WEB_ECOMMERCE')[:6]
    recent_anomalies = TreasuryMovement.objects.select_related('customer').exclude(audit_flag='Normal')[:8]

    return render(request, 'finance/cockpit.html', {
        'kpis': kpis,
        'kpis_json': json.dumps(kpis),
        'db_sig': _bi_db_signature(),
        'top_customers': top_customers,
        'top_products': top_products,
        'recent_web_orders': recent_web_orders,
        'recent_anomalies': recent_anomalies,
    })


@manager_required
def bi_chart_svg(request, chart_id):
    kpis = _compute_financial_kpis()
    svg = render_bi_svg(chart_id, kpis)
    resp = HttpResponse(svg, content_type='image/svg+xml; charset=utf-8')
    resp['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return resp


@manager_required
def bi_chart_code_api(request, chart_id):
    return JsonResponse(get_chart_python_bundle(chart_id))


@manager_required
def treasury_audit(request):
    if request.method == 'POST':
        op_type = request.POST.get('type_operation', 'Achat (Décaissement)')
        raw_amt = Decimal(str(request.POST.get('montant', '0') or '0'))
        caisse = request.POST.get('caisse_name', 'Hors Caisse')
        pay_mode = request.POST.get('payment_mode', 'Chèque')
        desc = (request.POST.get('description') or '').strip()
        is_achat = (op_type == 'Achat (Décaissement)')
        signed_amt = -abs(raw_amt) if is_achat else abs(raw_amt)

        mv = TreasuryMovement.objects.create(
            treasury_payment_id=str(uuid.uuid4()).upper(),
            movement_date=timezone.localdate(),
            caisse_name=caisse,
            payment_mode=pay_mode,
            montant=signed_amt,
            type_operation=op_type,
            est_achat=is_achat,
            est_operation_caisse=(caisse != 'Hors Caisse'),
            description=desc or f"Saisie manuelle ({op_type})",
            reference=f"MAN-{timezone.now().strftime('%y%m%d%H%M')}",
            source='MANUEL',
        )
        messages.success(request, f"Mouvement de trésorerie enregistré ({mv.montant} — Statut Audit : {mv.audit_flag}).")
        return redirect('finance:treasury')

    flag_filter = request.GET.get('flag', 'flagged')
    caisse_filter = request.GET.get('caisse', '')
    q = request.GET.get('q', '').strip()

    qs = TreasuryMovement.objects.select_related('customer', 'order').all()
    if flag_filter == 'flagged':
        qs = qs.exclude(audit_flag='Normal')
    elif flag_filter in ('Annulé / Supprimé', 'Montant Élevé (>= 5 000)', 'Micro-mouvement (< 1)', 'Normal'):
        qs = qs.filter(audit_flag=flag_filter)
    if caisse_filter:
        qs = qs.filter(caisse_name=caisse_filter)
    if q:
        qs = qs.filter(
            Q(treasury_payment_id__icontains=q)
            | Q(description__icontains=q)
            | Q(reference__icontains=q)
            | Q(customer__nom_client__icontains=q)
        )

    counts = dict(TreasuryMovement.objects.values_list('audit_flag').annotate(cnt=Count('id')))
    flagged_cnt = sum(v for k, v in counts.items() if k != 'Normal')
    caisses = list(TreasuryMovement.objects.values_list('caisse_name', flat=True).distinct().order_by('caisse_name'))

    caisse_stats = list(
        TreasuryMovement.objects.filter(est_supprime=False)
        .values('caisse_name')
        .annotate(
            inflows=Sum(Case(When(est_achat=False, montant__gt=0, then='montant'), default=Decimal('0.00'))),
            outflows=Sum(Case(When(est_achat=True, then='montant'), default=Decimal('0.00'))),
            txns=Count('id'),
        )
        .order_by('-inflows')
    )

    paginator = Paginator(qs, 25)
    return render(request, 'finance/treasury.html', {
        'kpis_json': json.dumps(_compute_financial_kpis()),
        'db_sig': _bi_db_signature(),
        'page_obj': paginator.get_page(request.GET.get('page')),
        'flag_filter': flag_filter,
        'caisse_filter': caisse_filter,
        'q': q,
        'counts': counts,
        'flagged_cnt': flagged_cnt,
        'total_cnt': TreasuryMovement.objects.count(),
        'caisses': caisses,
        'caisse_stats': caisse_stats,
    })


@manager_required
@require_POST
def toggle_treasury_cancel(request, pk):
    mv = get_object_or_404(TreasuryMovement, pk=pk)
    mv.est_supprime = not mv.est_supprime
    mv.save()
    messages.info(request, f"Statut mis à jour : {mv.treasury_payment_id[:8]}… → {mv.audit_flag}")
    return redirect(request.META.get('HTTP_REFERER') or 'finance:treasury')


@manager_required
def margins_control(request):
    kpis = _compute_financial_kpis()
    catalog_prods = Product.objects.select_related('family').filter(est_catalogue=True, prix_achat_ht__isnull=False, prix_vente_ht__gt=0)
    below_cost_catalog = catalog_prods.filter(prix_vente_ht__lt=F('prix_achat_ht')).order_by('-total_sold_ttc')[:25]
    top_margin_prods = (
        catalog_prods.annotate(unit_margin=F('prix_vente_ht') - F('prix_achat_ht'))
        .filter(total_sold_ttc__gt=0)
        .order_by('-total_sold_ttc')[:20]
    )
    families = ProductFamily.objects.filter(historical_revenue_ttc__gt=0).order_by('-historical_revenue_ttc')
    return render(request, 'finance/margins.html', {
        'kpis': kpis,
        'kpis_json': json.dumps(kpis),
        'db_sig': _bi_db_signature(),
        'below_cost_catalog': below_cost_catalog,
        'top_margin_prods': top_margin_prods,
        'families': families,
        'non_catalog_count': Product.objects.filter(est_catalogue=False).count(),
    })


@manager_required
def customer_geography(request):
    kpis = _compute_financial_kpis()
    top_customers = Customer.objects.order_by('-historical_revenue_ttc')[:25]
    seg_breakdown = list(
        Customer.objects.values('segment_client')
        .annotate(clients=Count('id'), rev_ttc=Sum('historical_revenue_ttc'))
        .order_by('-rev_ttc')
    )
    return render(request, 'finance/geography.html', {
        'kpis': kpis,
        'kpis_json': json.dumps(kpis),
        'db_sig': _bi_db_signature(),
        'geo_json': json.dumps(kpis['geo_points']),
        'top_customers': top_customers,
        'seg_breakdown': seg_breakdown,
    })


@manager_required
def powerbi_gallery(request):
    pages = [
        {'id': 'p01', 'title': '01 — Executive Overview', 'img': 'bi_exports/p01_full.png',
         'desc': 'Vue exécutive : CA TTC (1,05M), Paiements (941,54K), Trésorerie nette (+227,20K), Top 8 Produits, Carte France et Familles.'},
        {'id': 'p02', 'title': '02 — Product & Sales Analytics', 'img': 'bi_exports/p02_full.png',
         'desc': 'Top 10 CA, Top 10 Quantités, Bottom 10 positifs, Barres de toutes les familles actives, Courbe de Pareto et Matrice.'},
        {'id': 'p03', 'title': '03 — Customer & Geo Intelligence', 'img': 'bi_exports/p03_full.png',
         'desc': 'Carte géographique Azure Maps des villes clientes (Paris 304,96K, Toulouse, Lille, Lyon, Marseille), Top 10 clients & Segments.'},
        {'id': 'p04', 'title': '04 — Treasury & Cash Audit', 'img': 'bi_exports/p04_full.png',
         'desc': 'Entrées/Sorties par caisse, Position cumulée, Modes de règlement et Audit instantané des 178 mouvements signalés.'},
        {'id': 'p05', 'title': '05 — Financial Diagnostics', 'img': 'bi_exports/p05_full.png',
         'desc': 'Pont de trésorerie mensuel (Waterfall), Taux de recouvrement (89,3 %), Comparaison trimestrielle et Scorecard mensuel.'},
        {'id': 'p06', 'title': '06 — Transaction Explorer', 'img': 'bi_exports/p06_full.png',
         'desc': 'Top 10 plus gros / plus petits documents, explorateur multi-filtres et Drill-Through client / produit.'},
        {'id': 'p07', 'title': '07 — Prévisions Ventes &amp; Risques', 'img': 'bi_exports/p07_full.png',
         'desc': 'Trajectoire prévisionnelle du chiffre d’affaires (M+1 à M+3), ventes historiques vs prévues et simulation de marge aux remises.'},
        {'id': 'p08', 'title': '08 — Segmentation Produits &amp; Clients', 'img': 'bi_exports/p08_full.png',
         'desc': 'Contribution des 4 segments commerciaux du catalogue (Produits à forte performance, Fort potentiel, Faible rotation) et profils clients.'},
        {'id': 'p09', 'title': '09 — Pilotage Trésorerie &amp; Facturation', 'img': 'bi_exports/p09_full.png',
         'desc': 'Audit des 4 piliers de vulnérabilité financière, seuil critique de remise (-25 %) et suivi des comptes clients.'},
    ]
    return render(request, 'finance/powerbi_gallery.html', {'pages': pages})


def _sys_python_exe() -> str:
    import shutil
    cand = r"C:\Users\balki\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_qbz5n2kfra8p0\python.exe"
    if Path(cand).exists():
        return cand
    return shutil.which('python') or 'python'


@manager_required
def python_bi_project_view(request):
    import importlib.util
    import subprocess
    import time

    py_proj = settings.BASE_DIR.parent.parent / 'Pharmacy_PowerBI_Python_Project'
    cat_path = py_proj / 'python_charts' / 'catalog.py'
    charts = []
    if cat_path.exists():
        spec_mod = importlib.util.spec_from_file_location('py_pbi_catalog', str(cat_path))
        mod = importlib.util.module_from_spec(spec_mod)
        spec_mod.loader.exec_module(mod)
        charts = list(mod.CHARTS_SPECS)

    valid_ids = {c['id'] for c in charts}
    if request.method == 'POST':
        action = request.POST.get('action', '')
        try:
            if action == 'run_chart':
                cid = request.POST.get('chart_id', '')
                new_code = request.POST.get('code', '')
                if cid in valid_ids and new_code.strip():
                    target_py = py_proj / 'python_charts' / f'{cid}.py'
                    target_py.write_text(new_code, encoding='utf-8')
                    res = subprocess.run([_sys_python_exe(), str(target_py)], capture_output=True, text=True, timeout=25)
                    if res.returncode == 0:
                        messages.success(request, f"Script {cid}.py sauvegardé et exécuté avec Matplotlib !")
                    else:
                        messages.error(request, f"Erreur Python dans {cid}.py : {res.stderr[-300:]}")
            elif action == 'rebuild_pbip':
                build_script = py_proj / 'scripts' / 'build_python_pbip.py'
                res = subprocess.run([_sys_python_exe(), str(build_script)], capture_output=True, text=True, timeout=45, cwd=str(py_proj))
                if res.returncode == 0:
                    messages.success(request, "Nouveau projet Pharmacy_Python_BI.pbip et 12 visuels Matplotlib régénérés depuis dw_nadine !")
                else:
                    messages.error(request, f"Erreur build_python_pbip : {res.stderr[-300:]}")
        except Exception as exc:
            messages.error(request, f"Erreur d'exécution Python : {exc}")
        return redirect('finance:python_bi')

    enriched = []
    for c in charts:
        py_file = py_proj / 'python_charts' / f"{c['id']}.py"
        enriched.append({
            **c,
            'file_code': py_file.read_text(encoding='utf-8') if py_file.exists() else c['code'],
            'py_file_path': str(py_file),
        })

    return render(request, 'finance/python_bi_project.html', {
        'charts': enriched,
        'pbip_path': str(py_proj / 'powerbi_python' / 'Pharmacy_Python_BI.pbip'),
        'py_home_dir': r"C:\Users\balki\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_qbz5n2kfra8p0",
        'cache_ts': int(time.time()),
    })


@manager_required
def python_bi_chart_png(request, chart_id):
    py_proj = settings.BASE_DIR.parent.parent / 'Pharmacy_PowerBI_Python_Project'
    safe_id = ''.join(ch for ch in chart_id if ch.isalnum() or ch == '_')
    img_path = py_proj / 'data' / 'rendered' / f'{safe_id}.png'
    if not img_path.exists():
        return HttpResponse(status=404)
    resp = HttpResponse(img_path.read_bytes(), content_type='image/png')
    resp['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    return resp


@manager_required
def export_treasury_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="paravita_treasury_audit.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['ID', 'Date', 'Type', 'Sens', 'Montant', 'Caisse', 'Mode', 'Client', 'AuditFlag', 'Source'])
    for m in TreasuryMovement.objects.select_related('customer').all()[:2000]:
        writer.writerow([
            m.treasury_payment_id, m.movement_date, m.type_operation, m.sens_flux,
            m.montant, m.caisse_name, m.payment_mode,
            m.customer.nom_client if m.customer else '', m.audit_flag, m.source
        ])
    return response


@manager_required
def export_orders_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="paravita_orders.csv"'
    response.write('\ufeff')
    writer = csv.writer(response, delimiter=';')
    writer.writerow(['Numero', 'Date', 'Client', 'Ville', 'Type', 'Paiement', 'HT', 'Remise', 'TVA', 'TTC', 'MargeCatalogue', 'Statut', 'Source'])
    for o in Order.objects.select_related('customer').all()[:2000]:
        writer.writerow([
            o.order_number, o.order_date.strftime('%Y-%m-%d'), o.customer.nom_client, o.customer.ville,
            o.doc_type, o.payment_mode, o.montant_net_ht, o.montant_remise, o.montant_tva, o.montant_ttc,
            o.marge_brute_catalog or '', o.status, o.source
        ])
    return response


@manager_required
def api_summary(request):
    return JsonResponse(_compute_financial_kpis())


@manager_required
def api_bi_charts(request):
    kpis = _compute_financial_kpis()
    risk_report, _ = get_financial_risk_report(force_retrain=(request.GET.get('retrain') == '1'))
    return JsonResponse({
        'bi': kpis,
        'risk': risk_report,
    })


@manager_required
def risk_ai_study(request):
    force_retrain = request.GET.get('retrain') == '1' or (
        request.method == 'POST' and request.POST.get('action') == 'retrain'
    )
    report, _ = get_financial_risk_report(force_retrain=force_retrain)
    if force_retrain:
        messages.success(
            request,
            f"Modèles Machine Learning ré-entraînés sur {report['treasury']['total_rows']} écritures de trésorerie "
            f"en {report['treasury']['train_seconds']} s."
        )

    sim_defaults = {
        'montant': '6200',
        'caisse_name': 'Hors Caisse' if 'Hors Caisse' in report['choices']['caisses'] else (report['choices']['caisses'][0] if report['choices']['caisses'] else 'Caisse 3'),
        'payment_mode': report['choices']['modes'][0] if report['choices']['modes'] else 'Carte Bancaire',
        'type_operation': report['choices']['types'][0] if report['choices']['types'] else 'Vente (Encaissement)',
        'sens': 'sortie',
        'canal': 'hors_caisse',
        'day_of_week': '4',
        'month_num': '4',
        'is_end_of_month': '1',
    }
    sim_result = None
    if request.method == 'POST' and request.POST.get('action') == 'simulate':
        sim_defaults = {
            'montant': request.POST.get('montant', '1200'),
            'caisse_name': request.POST.get('caisse_name', sim_defaults['caisse_name']),
            'payment_mode': request.POST.get('payment_mode', sim_defaults['payment_mode']),
            'type_operation': request.POST.get('type_operation', sim_defaults['type_operation']),
            'sens': request.POST.get('sens', 'entree'),
            'canal': request.POST.get('canal', 'caisse'),
            'day_of_week': request.POST.get('day_of_week', '2'),
            'month_num': request.POST.get('month_num', '5'),
            'is_end_of_month': '1' if request.POST.get('is_end_of_month') else '0',
        }

    try:
        sim_amt = float(str(sim_defaults['montant']).replace(',', '.'))
    except ValueError:
        sim_amt = 1200.0

    sim_result = predict_treasury_risk(
        montant=sim_amt,
        caisse_name=sim_defaults['caisse_name'],
        payment_mode=sim_defaults['payment_mode'],
        type_operation=sim_defaults['type_operation'],
        est_achat=(sim_defaults['sens'] == 'sortie'),
        est_operation_caisse=(sim_defaults['canal'] == 'caisse'),
        day_of_week=int(sim_defaults['day_of_week'] or 2),
        month_num=int(sim_defaults['month_num'] or 5),
        is_end_of_month=(sim_defaults['is_end_of_month'] == '1'),
    )

    return render(request, 'finance/risk_ai.html', {
        'report': report,
        'sim': sim_defaults,
        'sim_result': sim_result,
    })


@manager_required
def api_risk_summary(request):
    report, _ = get_financial_risk_report()
    return JsonResponse(report)


@manager_required
def failure_report_view(request):
    kpis = _compute_financial_kpis()
    risk_report, _ = get_financial_risk_report()
    invoice_audit = build_invoice_failure_audit()
    return render(request, 'finance/failure_report.html', {
        'kpis': kpis,
        'report': risk_report,
        'inv': invoice_audit,
    })


SUPERVISED_NB_BENCHMARKS = [
    {'name': 'XGBoost', 'f1_train': 0.6117, 'f1_cv': 0.5154, 'f1_test': 0.5289, 'acc_test': 53.23, 'gap': 0.0828, 'time_s': 30.19},
    {'name': 'Random Forest', 'f1_train': 0.6979, 'f1_cv': 0.4939, 'f1_test': 0.5379, 'acc_test': 54.44, 'gap': 0.1600, 'time_s': 23.04},
    {'name': 'CART', 'f1_train': 0.5805, 'f1_cv': 0.4874, 'f1_test': 0.4491, 'acc_test': 45.97, 'gap': 0.1313, 'time_s': 4.48},
    {'name': 'KNN (k=41)', 'f1_train': 0.8153, 'f1_cv': 0.4754, 'f1_test': 0.4974, 'acc_test': 50.40, 'gap': 0.3179, 'time_s': 10.76},
    {'name': 'SVM (RBF)', 'f1_train': 0.5097, 'f1_cv': 0.4570, 'f1_test': 0.4820, 'acc_test': 48.79, 'gap': 0.0278, 'time_s': 21.28},
    {'name': 'Naive Bayes', 'f1_train': 0.4349, 'f1_cv': 0.4137, 'f1_test': 0.4715, 'acc_test': 50.00, 'gap': -0.0366, 'time_s': 0.38},
]

ELBOW_NB_DATA = [
    [2, 18765.1], [3, 10805.7], [4, 8597.6], [5, 7065.6], [6, 6209.7],
    [7, 5566.5], [8, 4988.7], [9, 4532.0], [10, 4050.2], [12, 3493.4], [15, 2873.1], [20, 2245.2],
]

PCA_NB_DATA = [
    {'pc': 'PC1', 'val': 1.254, 'cum': 20.9},
    {'pc': 'PC2', 'val': 1.139, 'cum': 39.9},
    {'pc': 'PC3 (Kaiser)', 'val': 1.011, 'cum': 56.7},
    {'pc': 'PC4', 'val': 0.975, 'cum': 73.0},
    {'pc': 'PC5', 'val': 0.832, 'cum': 86.8},
    {'pc': 'PC6', 'val': 0.790, 'cum': 100.0},
]


def _build_ml_failure_tmdl(risk_report, invoice_audit):
    def _esc(val):
        return str(val).replace('"', "'")

    rows = []
    for i, ax in enumerate(risk_report['composite']['axes'], start=1):
        pct = round(ax['score'] / max(1, ax['max']), 4)
        rows.append(f'\t\t\t\t        {{"Axes", "{_esc(ax["label"])}", {ax["score"]}, {ax["max"]}, {pct}, "Score {ax["score"]}/{ax["max"]} pts", {i}}}')

    for i, st in enumerate(risk_report['margin']['stress_levels'], start=1):
        pct = round(st['sim_margin_pct'] / 100.0, 4)
        rows.append(f'\t\t\t\t        {{"Stress", "-{st["discount_pct"]}% Remise", {st["sim_margin_ht"]}, {st["negative_skus"]}, {pct}, "{st["negative_skus"]} SKUs en perte ({st["sim_margin_pct"]}%)", {i}}}')

    for i, cl in enumerate(risk_report['client_liq']['clusters'], start=1):
        rev_share = cl.get('rev_share_pct', 0)
        rows.append(f'\t\t\t\t        {{"ClientSeg", "{_esc(cl["profile"])} ({cl["count"]})", {cl["total_rev_ttc"]}, {cl["open_balance"]}, {round(rev_share / 100.0, 4)}, "CA TTC vs Solde ouvert", {i}}}')

    rows.append(f'\t\t\t\t        {{"Audit", "Factures Marge Negative", {invoice_audit["neg_margin_count"]}, {invoice_audit["total_orders"]}, {round(invoice_audit["neg_margin_count"] / max(1, invoice_audit["total_orders"]), 4)}, "Commandes sous cout catalogue", 1}}')
    rows.append(f'\t\t\t\t        {{"Audit", "Factures Credit En Attente", {invoice_audit["credit_pending_ttc"]}, {invoice_audit["credit_pending_count"]}, {round(risk_report["client_liq"]["collection_rate_pct"] / 100.0, 4)}, "Recouvrement global {risk_report["client_liq"]["collection_rate_pct"]}%", 2}}')
    rows.append(f'\t\t\t\t        {{"Audit", "Anomalies Isolation Forest", {risk_report["treasury"]["iforest_total_flagged"]}, {risk_report["treasury"]["iforest_hidden_normal"]}, {round(risk_report["treasury"]["cancel_rate_pct"] / 100.0, 4)}, "Flux total {risk_report["treasury"]["total_rows"]}", 3}}')

    table_rows = ",\n".join(rows)
    return (
        "table ML_Failure_Study\n"
        "\tlineageTag: e3457507-3ef9-5579-bfaf-6a6b6b6ad160\n\n"
        "\tcolumn Section\n\t\tdataType: string\n\t\tlineageTag: 8e89c888-4636-5b09-9787-10cf9c774527\n\t\tsummarizeBy: none\n\t\tsourceColumn: Section\n\n"
        "\tcolumn ItemLabel\n\t\tdataType: string\n\t\tsortByColumn: SortOrder\n\t\tlineageTag: cdd7809a-1075-5875-bdcf-82d0350cdc6b\n\t\tsummarizeBy: none\n\t\tsourceColumn: ItemLabel\n\n"
        "\tcolumn Metric1\n\t\tdataType: double\n\t\tformatString: #,##0.00\n\t\tlineageTag: 30b8a38e-8d79-5073-9523-2a6868e46dc4\n\t\tsummarizeBy: sum\n\t\tsourceColumn: Metric1\n\n"
        "\tcolumn Metric2\n\t\tdataType: double\n\t\tformatString: #,##0.0\n\t\tlineageTag: 8da17459-5b2d-57cc-be0a-efc5ec6ec3f2\n\t\tsummarizeBy: sum\n\t\tsourceColumn: Metric2\n\n"
        "\tcolumn Metric3\n\t\tdataType: double\n\t\tformatString: 0.0%\n\t\tlineageTag: bdd9e1b9-cba1-519f-af0f-fea2b6bd18ea\n\t\tsummarizeBy: average\n\t\tsourceColumn: Metric3\n\n"
        "\tcolumn Note\n\t\tdataType: string\n\t\tlineageTag: 00afe615-4a03-54a2-804e-5b33ca18b303\n\t\tsummarizeBy: none\n\t\tsourceColumn: Note\n\n"
        "\tcolumn SortOrder\n\t\tdataType: int64\n\t\tisHidden\n\t\tformatString: 0\n\t\tlineageTag: 8bd94d8b-3640-5121-9c90-75290a5c5d42\n\t\tsummarizeBy: none\n\t\tsourceColumn: SortOrder\n\n"
        "\tpartition ML_Failure_Study = m\n"
        "\t\tmode: import\n"
        "\t\tsource =\n"
        "\t\t\t\tlet\n"
        "\t\t\t\t    Source = #table(type table [Section = text, ItemLabel = text, Metric1 = number, Metric2 = number, Metric3 = number, Note = text, SortOrder = Int64.Type], {\n"
        f"{table_rows}\n"
        "\t\t\t\t    })\n"
        "\t\t\t\tin\n"
        "\t\t\t\t    Source\n"
    )


def _render_ml_powerbi_csv(risk_report, invoice_audit):
    import io
    buf = io.StringIO()
    buf.write('\ufeff')
    w = csv.writer(buf, delimiter=';')
    w.writerow(['Section', 'ItemLabel', 'Metric1', 'Metric2', 'Metric3_Pct', 'Note', 'SortOrder'])
    for i, ax in enumerate(risk_report['composite']['axes'], start=1):
        w.writerow(['Axes_Faille', ax['label'], ax['score'], ax['max'], round(ax['score'] / max(1, ax['max']) * 100, 1), f"Score {ax['score']}/{ax['max']}", i])
    for i, st in enumerate(risk_report['margin']['stress_levels'], start=1):
        w.writerow(['StressTest_Remise', f"-{st['discount_pct']}% Remise", st['sim_margin_ht'], st['negative_skus'], st['sim_margin_pct'], f"{st['negative_skus']} SKUs en perte", i])
    for i, b in enumerate(risk_report['treasury']['benchmarks'], start=1):
        w.writerow(['Live_Tresorerie_ML', b['name'], b['auc'], b['accuracy'], round(b['f1'] * 100, 1), f"Recall {b['recall']} ({b['duration_s']}s)", i])
    for i, cl in enumerate(risk_report['client_liq']['clusters'], start=1):
        w.writerow(['Live_KMeans_Clients', cl['profile'], cl['total_rev_ttc'], cl['open_balance'], cl.get('rev_share_pct', 0), f"{cl['count']} clients", i])
    for i, m in enumerate(SUPERVISED_NB_BENCHMARKS, start=1):
        w.writerow(['Notebook_Supervised', m['name'], m['f1_cv'], m['f1_test'], m['acc_test'], f"Gap {m['gap']} ({m['time_s']}s)", i])
    for i, (k_val, inertie) in enumerate(ELBOW_NB_DATA, start=1):
        w.writerow(['Notebook_KMeans_Elbow', f"k={k_val}", inertie, k_val, 0, 'Inertie K-Means', i])
    for i, p in enumerate(PCA_NB_DATA, start=1):
        w.writerow(['Notebook_PCA_Kaiser', p['pc'], p['val'], p['cum'], p['cum'], 'Axe ACP', i])
    w.writerow(['Audit_Factures', 'Factures Marge Negative', invoice_audit['neg_margin_count'], invoice_audit['total_orders'], 0, 'Commandes sous cout', 1])
    w.writerow(['Audit_Factures', 'Factures Credit Attente', invoice_audit['credit_pending_ttc'], invoice_audit['credit_pending_count'], risk_report['client_liq']['collection_rate_pct'], 'Recouvrement TTC', 2])
    return buf.getvalue()


@manager_required
def ml_bi_presentation(request):
    force_retrain = request.GET.get('retrain') == '1'
    kpis = _compute_financial_kpis()
    risk_report, _ = get_financial_risk_report(force_retrain=force_retrain)
    invoice_audit = build_invoice_failure_audit()
    bi_dir = settings.BASE_DIR / 'static' / 'bi_exports'
    ml_exports_ready = (
        (bi_dir / 'p07_full.png').exists()
        and (bi_dir / 'p08_full.png').exists()
        and (bi_dir / 'p09_full.png').exists()
    )
    pbip_path = settings.BASE_DIR.parent / 'powerbi' / 'Pharmacy_Financial_BI.pbip'
    return render(request, 'finance/ml_bi_presentation.html', {
        'kpis': kpis,
        'kpis_json': json.dumps(kpis),
        'report': risk_report,
        'risk_json': json.dumps(risk_report),
        'inv': invoice_audit,
        'supervised_json': json.dumps(SUPERVISED_NB_BENCHMARKS),
        'elbow_json': json.dumps(ELBOW_NB_DATA),
        'pca_json': json.dumps(PCA_NB_DATA),
        'ml_exports_ready': ml_exports_ready,
        'pbip_exists': pbip_path.exists(),
    })


@manager_required
def export_ml_powerbi(request):
    fmt = request.POST.get('fmt') or request.GET.get('fmt', 'csv')
    risk_report, _ = get_financial_risk_report()
    invoice_audit = build_invoice_failure_audit()

    if fmt == 'sync_pbip' or request.method == 'POST':
        pbi_root = settings.BASE_DIR.parent / 'powerbi'
        tmdl_path = pbi_root / 'Pharmacy_Financial_BI.SemanticModel' / 'definition' / 'tables' / 'ML_Failure_Study.tmdl'
        csv_path = pbi_root / 'paravita_ml_powerbi_live.csv'
        tmdl_content = _build_ml_failure_tmdl(risk_report, invoice_audit)
        csv_content = _render_ml_powerbi_csv(risk_report, invoice_audit)
        if tmdl_path.parent.exists():
            tmdl_path.write_text(tmdl_content, encoding='utf-8')
        if pbi_root.exists():
            csv_path.write_text(csv_content, encoding='utf-8')
        messages.success(
            request,
            "Modèles ML exportés et synchronisés directement dans votre projet Power BI "
            "(ML_Failure_Study.tmdl + paravita_ml_powerbi_live.csv) ! "
            "Actualisez Power BI Desktop pour voir les nouvelles données."
        )
        return redirect('finance:ml_bi')

    if fmt == 'tmdl':
        tmdl_content = _build_ml_failure_tmdl(risk_report, invoice_audit)
        resp = HttpResponse(tmdl_content, content_type='text/plain; charset=utf-8')
        resp['Content-Disposition'] = 'attachment; filename="ML_Failure_Study.tmdl"'
        return resp

    csv_content = _render_ml_powerbi_csv(risk_report, invoice_audit)
    resp = HttpResponse(csv_content, content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = 'attachment; filename="paravita_ml_powerbi_live.csv"'
    return resp


@manager_required
def data_entry_view(request):
    if request.method == 'POST':
        entry_kind = request.POST.get('entry_kind', '')
        try:
            if entry_kind == 'customer':
                nom = (request.POST.get('nom_client') or '').strip()
                ville = request.POST.get('ville', 'Paris')
                segment = request.POST.get('segment_client', 'Particulier (Web)')
                solde = Decimal(str(request.POST.get('solde_actuel', '0') or '0').replace(',', '.'))
                email = (request.POST.get('email') or '').strip()
                reg_name, lat, lon = CITY_COORDS.get(ville, CITY_COORDS['Paris'])
                cust = Customer.objects.create(
                    code_client=f"DS-{uuid.uuid4().hex[:8].upper()}",
                    nom_client=nom or 'Client Dataset Parapharmacie',
                    ville=ville,
                    region=reg_name,
                    pays='France',
                    latitude=lat,
                    longitude=lon,
                    segment_client=segment,
                    est_identifie=(segment != 'Passager / Comptoir'),
                    solde_actuel=solde,
                    email=email,
                )
                messages.success(request, f"Client « {cust.nom_client} » ({cust.ville}) ajouté au dataset ! Les graphes Géo, BI & K-Means sont mis à jour.")
                return redirect('finance:data_entry')

            elif entry_kind == 'product':
                designation = (request.POST.get('designation') or '').strip()
                fam_id = request.POST.get('family_id')
                fam = get_object_or_404(ProductFamily, pk=fam_id) if fam_id else ProductFamily.objects.first()
                brand = (request.POST.get('brand') or '').strip() or 'Paravita'
                achat_raw = (request.POST.get('prix_achat_ht') or '').strip()
                achat = Decimal(achat_raw.replace(',', '.')) if achat_raw else None
                vente_ht = Decimal(str(request.POST.get('prix_vente_ht', '15') or '15').replace(',', '.'))
                tva = Decimal(str(request.POST.get('taux_tva', '19') or '19').replace(',', '.'))
                ttc = round(vente_ht * (Decimal('1') + tva / Decimal('100')), 3)
                stock = Decimal(str(request.POST.get('quantite_stock', '25') or '25').replace(',', '.'))
                prod = Product.objects.create(
                    code=f"SKU-{uuid.uuid4().hex[:6].upper()}",
                    designation=designation or 'Soin Parapharmacie Dataset',
                    family=fam,
                    brand=brand,
                    prix_achat_ht=achat,
                    prix_vente_ht=vente_ht,
                    taux_tva=tva,
                    prix_vente_ttc=ttc,
                    est_catalogue=(achat is not None),
                    quantite_stock=stock,
                )
                fam.sku_count += 1
                fam.save(update_fields=['sku_count'])
                messages.success(request, f"Produit « {prod.designation} » ({prod.prix_vente_ttc} TTC) ajouté au dataset !")
                return redirect('finance:data_entry')

            elif entry_kind == 'order':
                cust = get_object_or_404(Customer, pk=request.POST.get('customer_id'))
                prod = get_object_or_404(Product, pk=request.POST.get('product_id'))
                qty = max(1, int(request.POST.get('quantite', '1') or '1'))
                disc = max(Decimal('0'), min(Decimal('50'), Decimal(str(request.POST.get('discount_rate', '0') or '0').replace(',', '.'))))
                doc_type = request.POST.get('doc_type', 'FactureClient')
                pay_mode = request.POST.get('payment_mode', 'Carte Bancaire')
                caisse = request.POST.get('caisse_name', 'Caisse 3')

                with transaction.atomic():
                    brut_ht = round(prod.prix_vente_ht * qty, 2)
                    remise = round(brut_ht * (disc / Decimal('100')), 2)
                    net_ht = brut_ht - remise
                    tva_amt = round(net_ht * (prod.taux_tva / Decimal('100')), 2)
                    ttc_amt = net_ht + tva_amt
                    marge = round(net_ht - (prod.prix_achat_ht * qty), 2) if prod.prix_achat_ht is not None else None
                    is_credit = (pay_mode == 'Crédit Client')
                    order_num = f"FV-DS-{timezone.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"

                    order = Order.objects.create(
                        order_number=order_num,
                        customer=cust,
                        created_by=request.user,
                        doc_type=doc_type,
                        payment_mode=pay_mode,
                        caisse_name=caisse,
                        discount_rate=disc,
                        montant_brut_ht=brut_ht,
                        montant_remise=remise,
                        montant_net_ht=net_ht,
                        montant_tva=tva_amt,
                        montant_ttc=ttc_amt,
                        marge_brute_catalog=marge,
                        est_chiffre_affaires_valide=True,
                        status='EN_ATTENTE' if is_credit else 'PAYE',
                        source='WEB_ECOMMERCE',
                        notes='Ajout direct depuis Zone Dataset BI/ML',
                    )
                    OrderItem.objects.create(
                        order=order, product=prod, designation_snapshot=prod.designation,
                        quantite=Decimal(qty), prix_unitaire_ht=prod.prix_vente_ht,
                        prix_achat_ht=prod.prix_achat_ht, taux_tva=prod.taux_tva,
                        taux_remise=disc, montant_brut_ht=brut_ht, montant_remise=remise,
                        montant_net_ht=net_ht, montant_tva=tva_amt, montant_ttc=ttc_amt,
                        marge_brute=marge,
                    )
                    if prod.quantite_stock >= qty:
                        prod.quantite_stock -= Decimal(qty)
                    prod.total_sold_qty += Decimal(qty)
                    prod.total_sold_ttc += ttc_amt
                    prod.save(update_fields=['quantite_stock', 'total_sold_qty', 'total_sold_ttc'])

                    cust.historical_orders += 1
                    cust.historical_revenue_ttc += ttc_amt
                    if is_credit:
                        cust.solde_actuel += ttc_amt
                    cust.save(update_fields=['historical_orders', 'historical_revenue_ttc', 'solde_actuel'])

                    if not is_credit:
                        PaymentRecord.objects.create(
                            payment_id=f"PAY-DS-{uuid.uuid4().hex[:8].upper()}",
                            payment_date=timezone.localdate(), customer=cust, order=order,
                            payment_mode=pay_mode, montant=ttc_amt, montant_utilise=ttc_amt,
                            est_achat=False, type_paiement='Encaissement Client',
                            est_dans_tresorerie=True, reference=order_num, source='WEB_ECOMMERCE',
                        )
                        TreasuryMovement.objects.create(
                            treasury_payment_id=str(uuid.uuid4()).upper(),
                            movement_date=timezone.localdate(), caisse_name=caisse,
                            payment_mode=pay_mode, customer=cust, order=order,
                            montant=ttc_amt, type_operation='Vente (Encaissement)',
                            est_achat=False, est_operation_caisse=(caisse != 'Hors Caisse'),
                            description=f"Dataset Facture {order_num} — {cust.nom_client}",
                            reference=order_num, source='WEB_ECOMMERCE',
                        )
                messages.success(request, f"Facture {order_num} ({ttc_amt} TTC) ajoutée ! Les graphes BI, Marges, Trésorerie & ML sont actualisés.")
                return redirect('finance:data_entry')

            elif entry_kind == 'treasury':
                op_type = request.POST.get('type_operation', 'Vente (Encaissement)')
                raw_amt = Decimal(str(request.POST.get('montant', '0') or '0').replace(',', '.'))
                caisse = request.POST.get('caisse_name', 'Hors Caisse')
                pay_mode = request.POST.get('payment_mode', 'Virement / Autre')
                is_suppr = (request.POST.get('est_supprime') == '1')
                desc = (request.POST.get('description') or '').strip()
                is_achat = (op_type == 'Achat (Décaissement)')
                signed_amt = -abs(raw_amt) if is_achat else abs(raw_amt)
                mv = TreasuryMovement.objects.create(
                    treasury_payment_id=str(uuid.uuid4()).upper(),
                    movement_date=timezone.localdate(), caisse_name=caisse,
                    payment_mode=pay_mode, montant=signed_amt, type_operation=op_type,
                    est_achat=is_achat, est_operation_caisse=(caisse != 'Hors Caisse'),
                    est_supprime=is_suppr, description=desc or f"Ajout Dataset ({op_type})",
                    reference=f"DS-{timezone.now().strftime('%y%m%d%H%M')}", source='MANUEL',
                )
                messages.success(request, f"Mouvement trésorerie ajouté ({mv.montant} · Audit : {mv.audit_flag}). Modèles ML réactualisés !")
                return redirect('finance:data_entry')

            elif entry_kind == 'customer_edit':
                cust = get_object_or_404(Customer, pk=request.POST.get('pk'))
                nom = (request.POST.get('nom_client') or '').strip()
                ville = request.POST.get('ville') or cust.ville
                segment = request.POST.get('segment_client') or cust.segment_client
                solde = Decimal(str(request.POST.get('solde_actuel', cust.solde_actuel) or '0').replace(',', '.'))
                rev_raw = request.POST.get('historical_revenue_ttc')
                reg_name, lat, lon = CITY_COORDS.get(ville, CITY_COORDS.get(cust.ville, CITY_COORDS['Paris']))
                if nom:
                    cust.nom_client = nom
                cust.ville = ville
                cust.region = reg_name
                cust.latitude = lat
                cust.longitude = lon
                cust.segment_client = segment
                cust.est_identifie = (segment != 'Passager / Comptoir')
                cust.solde_actuel = solde
                if rev_raw not in (None, ''):
                    cust.historical_revenue_ttc = max(Decimal('0.00'), Decimal(str(rev_raw).replace(',', '.')))
                cust.email = (request.POST.get('email') or '').strip()
                cust.save()
                messages.success(request, f"Client « {cust.nom_client} » ({cust.ville}) modifié ! Les visuels Power BI Live sont actualisés.")
                return redirect('finance:data_entry')

            elif entry_kind == 'customer_delete':
                cust = get_object_or_404(Customer, pk=request.POST.get('pk'))
                cname = cust.nom_client
                try:
                    cust.delete()
                    messages.success(request, f"Client « {cname} » supprimé ! Les visuels Power BI Live sont actualisés.")
                except ProtectedError:
                    messages.warning(request, f"Impossible de supprimer « {cname} » car des factures lui sont rattachées. Supprimez d'abord ses factures.")
                return redirect('finance:data_entry')

            elif entry_kind == 'product_edit':
                prod = get_object_or_404(Product, pk=request.POST.get('pk'))
                old_fam = prod.family
                fam_id = request.POST.get('family_id')
                new_fam = get_object_or_404(ProductFamily, pk=fam_id) if fam_id else old_fam
                designation = (request.POST.get('designation') or '').strip()
                brand = (request.POST.get('brand') or '').strip()
                achat_raw = (request.POST.get('prix_achat_ht') or '').strip()
                vente_ht = Decimal(str(request.POST.get('prix_vente_ht', prod.prix_vente_ht) or prod.prix_vente_ht).replace(',', '.'))
                tva = Decimal(str(request.POST.get('taux_tva', prod.taux_tva) or prod.taux_tva).replace(',', '.'))
                stock = Decimal(str(request.POST.get('quantite_stock', prod.quantite_stock) or '0').replace(',', '.'))
                if designation:
                    prod.designation = designation
                if brand:
                    prod.brand = brand
                prod.family = new_fam
                prod.prix_achat_ht = Decimal(achat_raw.replace(',', '.')) if achat_raw else None
                prod.prix_vente_ht = vente_ht
                prod.taux_tva = tva
                prod.prix_vente_ttc = round(vente_ht * (Decimal('1') + tva / Decimal('100')), 3)
                prod.est_catalogue = (prod.prix_achat_ht is not None)
                prod.quantite_stock = stock
                prod.save()
                if old_fam.pk != new_fam.pk:
                    old_fam.sku_count = max(0, old_fam.sku_count - 1)
                    old_fam.save(update_fields=['sku_count'])
                    new_fam.sku_count += 1
                    new_fam.save(update_fields=['sku_count'])
                messages.success(request, f"Produit « {prod.designation} » modifié ! Les graphes Produits & Marges sont actualisés.")
                return redirect('finance:data_entry')

            elif entry_kind == 'product_delete':
                prod = get_object_or_404(Product, pk=request.POST.get('pk'))
                pname = prod.designation
                fam = prod.family
                try:
                    prod.delete()
                    fam.sku_count = max(0, fam.sku_count - 1)
                    fam.save(update_fields=['sku_count'])
                    messages.success(request, f"Produit « {pname} » supprimé ! Les visuels Power BI Live sont actualisés.")
                except ProtectedError:
                    messages.warning(request, f"Impossible de supprimer « {pname} » car ce produit figure sur des factures existantes.")
                return redirect('finance:data_entry')

            elif entry_kind == 'order_edit':
                order = get_object_or_404(Order.objects.select_related('customer'), pk=request.POST.get('pk'))
                qty = max(1, int(request.POST.get('quantite', '1') or '1'))
                disc = max(Decimal('0'), min(Decimal('50'), Decimal(str(request.POST.get('discount_rate', order.discount_rate) or '0').replace(',', '.'))))
                pay_mode = request.POST.get('payment_mode', order.payment_mode)
                caisse = request.POST.get('caisse_name', order.caisse_name)

                with transaction.atomic():
                    first_item = order.items.select_related('product').first()
                    if not first_item:
                        messages.warning(request, "Cette facture n'a aucune ligne produit modifiable.")
                        return redirect('finance:data_entry')

                    prod = first_item.product
                    cust = order.customer
                    old_qty = first_item.quantite
                    old_ttc = order.montant_ttc
                    old_net_ht = order.montant_net_ht
                    old_marge = order.marge_brute_catalog or Decimal('0.00')
                    was_credit = (order.payment_mode == 'Crédit Client')
                    is_credit = (pay_mode == 'Crédit Client')

                    brut_ht = round(first_item.prix_unitaire_ht * Decimal(qty), 2)
                    remise = round(brut_ht * (disc / Decimal('100')), 2)
                    net_ht = brut_ht - remise
                    tva_amt = round(net_ht * (first_item.taux_tva / Decimal('100')), 2)
                    new_ttc = net_ht + tva_amt
                    new_marge = round(net_ht - (first_item.prix_achat_ht * Decimal(qty)), 2) if first_item.prix_achat_ht is not None else None

                    first_item.quantite = Decimal(qty)
                    first_item.taux_remise = disc
                    first_item.montant_brut_ht = brut_ht
                    first_item.montant_remise = remise
                    first_item.montant_net_ht = net_ht
                    first_item.montant_tva = tva_amt
                    first_item.montant_ttc = new_ttc
                    first_item.marge_brute = new_marge
                    first_item.save()

                    order.payment_mode = pay_mode
                    order.caisse_name = caisse
                    order.discount_rate = disc
                    order.montant_brut_ht = brut_ht
                    order.montant_remise = remise
                    order.montant_net_ht = net_ht
                    order.montant_tva = tva_amt
                    order.montant_ttc = new_ttc
                    order.marge_brute_catalog = new_marge
                    order.status = 'EN_ATTENTE' if is_credit else 'PAYE'
                    order.save()

                    qty_delta = Decimal(qty) - old_qty
                    ttc_delta = new_ttc - old_ttc
                    prod.quantite_stock = max(Decimal('0.00'), prod.quantite_stock - qty_delta)
                    prod.total_sold_qty = max(Decimal('0.00'), prod.total_sold_qty + qty_delta)
                    prod.total_sold_ttc = max(Decimal('0.00'), prod.total_sold_ttc + ttc_delta)
                    prod.save(update_fields=['quantite_stock', 'total_sold_qty', 'total_sold_ttc'])

                    cust.historical_revenue_ttc = max(Decimal('0.00'), cust.historical_revenue_ttc + ttc_delta)
                    if was_credit:
                        cust.solde_actuel -= old_ttc
                    if is_credit:
                        cust.solde_actuel += new_ttc
                    cust.save(update_fields=['historical_revenue_ttc', 'solde_actuel'])

                    if is_credit:
                        PaymentRecord.objects.filter(order=order).delete()
                        TreasuryMovement.objects.filter(order=order).delete()
                    else:
                        pr = PaymentRecord.objects.filter(order=order).first()
                        if pr:
                            pr.payment_mode = pay_mode
                            pr.montant = new_ttc
                            pr.montant_utilise = new_ttc
                            pr.save()
                        else:
                            PaymentRecord.objects.create(
                                payment_id=f"PAY-DS-{uuid.uuid4().hex[:8].upper()}",
                                payment_date=timezone.localdate(), customer=cust, order=order,
                                payment_mode=pay_mode, montant=new_ttc, montant_utilise=new_ttc,
                                est_achat=False, type_paiement='Encaissement Client',
                                est_dans_tresorerie=True, reference=order.order_number, source='WEB_ECOMMERCE',
                            )
                        mv = TreasuryMovement.objects.filter(order=order).first()
                        if mv:
                            mv.caisse_name = caisse
                            mv.payment_mode = pay_mode
                            mv.montant = new_ttc
                            mv.est_operation_caisse = (caisse != 'Hors Caisse')
                            mv.save()
                        else:
                            TreasuryMovement.objects.create(
                                treasury_payment_id=str(uuid.uuid4()).upper(),
                                movement_date=timezone.localdate(), caisse_name=caisse,
                                payment_mode=pay_mode, customer=cust, order=order,
                                montant=new_ttc, type_operation='Vente (Encaissement)',
                                est_achat=False, est_operation_caisse=(caisse != 'Hors Caisse'),
                                description=f"Dataset Facture {order.order_number} — {cust.nom_client}",
                                reference=order.order_number, source='WEB_ECOMMERCE',
                            )

                    if order.source == 'DW_IMPORT':
                        snap = MonthlySnapshot.objects.filter(annee_mois=order.order_date.strftime('%Y-%m')).first()
                        if snap:
                            snap.revenue_ttc = max(Decimal('0.00'), snap.revenue_ttc + ttc_delta)
                            snap.revenue_ht = max(Decimal('0.00'), snap.revenue_ht + (net_ht - old_net_ht))
                            if new_marge is not None:
                                snap.gross_margin_covered += (new_marge - old_marge)
                            snap.save()

                messages.success(request, f"Facture {order.order_number} modifiée ({new_ttc} TTC) ! Tous les graphiques BI & ML sont actualisés.")
                return redirect('finance:data_entry')

            elif entry_kind == 'order_delete':
                order = get_object_or_404(Order.objects.select_related('customer'), pk=request.POST.get('pk'))
                onum = order.order_number
                with transaction.atomic():
                    cust = order.customer
                    for item in order.items.select_related('product').all():
                        prod = item.product
                        prod.quantite_stock += item.quantite
                        prod.total_sold_qty = max(Decimal('0.00'), prod.total_sold_qty - item.quantite)
                        prod.total_sold_ttc = max(Decimal('0.00'), prod.total_sold_ttc - item.montant_ttc)
                        prod.save(update_fields=['quantite_stock', 'total_sold_qty', 'total_sold_ttc'])

                    cust.historical_orders = max(0, cust.historical_orders - 1)
                    cust.historical_revenue_ttc = max(Decimal('0.00'), cust.historical_revenue_ttc - order.montant_ttc)
                    if order.payment_mode == 'Crédit Client':
                        cust.solde_actuel = max(Decimal('0.00'), cust.solde_actuel - order.montant_ttc)
                    cust.save(update_fields=['historical_orders', 'historical_revenue_ttc', 'solde_actuel'])

                    if order.source == 'DW_IMPORT':
                        snap = MonthlySnapshot.objects.filter(annee_mois=order.order_date.strftime('%Y-%m')).first()
                        if snap:
                            snap.revenue_ttc = max(Decimal('0.00'), snap.revenue_ttc - order.montant_ttc)
                            snap.revenue_ht = max(Decimal('0.00'), snap.revenue_ht - order.montant_net_ht)
                            if order.marge_brute_catalog is not None:
                                snap.gross_margin_covered -= order.marge_brute_catalog
                            snap.sales_count = max(0, snap.sales_count - 1)
                            snap.save()

                    PaymentRecord.objects.filter(order=order).delete()
                    TreasuryMovement.objects.filter(order=order).delete()
                    order.delete()
                messages.success(request, f"Facture {onum} supprimée ! Les graphiques Power BI Live & ML sont recalculés.")
                return redirect('finance:data_entry')

            elif entry_kind == 'treasury_edit':
                mv = get_object_or_404(TreasuryMovement, pk=request.POST.get('pk'))
                old_signed = mv.montant
                old_suppr = mv.est_supprime
                op_type = request.POST.get('type_operation', mv.type_operation)
                raw_amt = Decimal(str(request.POST.get('montant', abs(mv.montant)) or '0').replace(',', '.'))
                caisse = request.POST.get('caisse_name', mv.caisse_name)
                pay_mode = request.POST.get('payment_mode', mv.payment_mode)
                is_suppr = (request.POST.get('est_supprime') == '1')
                desc = (request.POST.get('description') or '').strip()
                is_achat = (op_type == 'Achat (Décaissement)')
                new_signed = -abs(raw_amt) if is_achat else abs(raw_amt)

                mv.type_operation = op_type
                mv.montant = new_signed
                mv.caisse_name = caisse
                mv.payment_mode = pay_mode
                mv.est_achat = is_achat
                mv.est_operation_caisse = (caisse != 'Hors Caisse')
                mv.est_supprime = is_suppr
                if desc:
                    mv.description = desc
                mv.save()

                if mv.source == 'DW_IMPORT':
                    snap = MonthlySnapshot.objects.filter(annee_mois=mv.movement_date.strftime('%Y-%m')).first()
                    if snap:
                        if not old_suppr:
                            if old_signed >= 0:
                                snap.cash_inflows = max(Decimal('0.00'), snap.cash_inflows - old_signed)
                            else:
                                snap.cash_outflows = max(Decimal('0.00'), snap.cash_outflows - abs(old_signed))
                        if not is_suppr:
                            if new_signed >= 0:
                                snap.cash_inflows += new_signed
                            else:
                                snap.cash_outflows += abs(new_signed)
                        snap.save()

                messages.success(request, f"Mouvement trésorerie modifié ({mv.montant} · Audit : {mv.audit_flag}). Graphiques BI/ML actualisés !")
                return redirect('finance:data_entry')

            elif entry_kind == 'treasury_delete':
                mv = get_object_or_404(TreasuryMovement, pk=request.POST.get('pk'))
                ref = mv.reference or mv.treasury_payment_id[:8]
                if mv.source == 'DW_IMPORT' and not mv.est_supprime:
                    snap = MonthlySnapshot.objects.filter(annee_mois=mv.movement_date.strftime('%Y-%m')).first()
                    if snap:
                        if mv.montant >= 0:
                            snap.cash_inflows = max(Decimal('0.00'), snap.cash_inflows - mv.montant)
                        else:
                            snap.cash_outflows = max(Decimal('0.00'), snap.cash_outflows - abs(mv.montant))
                        snap.save()
                mv.delete()
                messages.success(request, f"Mouvement trésorerie {ref} supprimé ! Graphiques Power BI Live & ML actualisés.")
                return redirect('finance:data_entry')
        except Exception as exc:
            messages.error(request, f"Erreur lors de la mise à jour du dataset : {exc}")

    return render(request, 'finance/data_entry.html', {
        'customers': Customer.objects.order_by('-id')[:100],
        'products': Product.objects.select_related('family').filter(prix_vente_ttc__gt=0).order_by('-total_sold_ttc')[:120],
        'families': ProductFamily.objects.order_by('name'),
        'cities': list(CITY_COORDS.keys()),
        'counts': {
            'customers': Customer.objects.count(),
            'products': Product.objects.count(),
            'orders': Order.objects.count(),
            'treasury': TreasuryMovement.objects.count(),
        },
        'recent_customers': Customer.objects.order_by('-id')[:12],
        'recent_products': Product.objects.select_related('family').order_by('-id')[:12],
        'recent_orders': Order.objects.select_related('customer').prefetch_related('items').order_by('-id')[:12],
        'recent_treasury': TreasuryMovement.objects.order_by('-id')[:12],
    })
