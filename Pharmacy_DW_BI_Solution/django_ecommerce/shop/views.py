from decimal import Decimal
import uuid
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Customer, Order, OrderItem, Product, ProductFamily, UserProfile
from .permissions import is_manager_or_admin, manager_required
from finance.models import PaymentRecord, TreasuryMovement

CITY_COORDS = {
    'Paris': ('Île-de-France', Decimal('48.8566'), Decimal('2.3522')),
    'Lyon': ('Auvergne-Rhône-Alpes', Decimal('45.7640'), Decimal('4.8357')),
    'Marseille': ('Provence-Alpes-Côte d\'Azur', Decimal('43.2965'), Decimal('5.3698')),
    'Toulouse': ('Occitanie', Decimal('43.6047'), Decimal('1.4442')),
    'Lille': ('Hauts-de-France', Decimal('50.6292'), Decimal('3.0573')),
    'Bordeaux': ('Nouvelle-Aquitaine', Decimal('44.8378'), Decimal('-0.5792')),
    'Nantes': ('Pays de la Loire', Decimal('47.2184'), Decimal('-1.5536')),
    'Nice': ('Provence-Alpes-Côte d\'Azur', Decimal('43.7102'), Decimal('7.2620')),
}


def _compute_cart_details(request):
    cart = request.session.get('cart', {})
    discount_rate = Decimal(str(request.session.get('cart_discount', '0')))
    if discount_rate < 0:
        discount_rate = Decimal('0')
    if discount_rate > Decimal('30'):
        discount_rate = Decimal('30')

    items = []
    brut_ht = Decimal('0.00')
    remise_total = Decimal('0.00')
    net_ht = Decimal('0.00')
    tva_total = Decimal('0.00')
    ttc_total = Decimal('0.00')
    margin_covered = Decimal('0.00')
    net_ht_covered = Decimal('0.00')
    below_cost_items = []

    pks = [int(k) for k in cart.keys() if k.isdigit()]
    prod_map = Product.objects.select_related('family').in_bulk(pks)

    for k, entry in cart.items():
        if not k.isdigit():
            continue
        prod = prod_map.get(int(k))
        if not prod:
            continue
        qty = max(1, int(entry.get('qty', 1)))
        line_brut_ht = round(prod.prix_vente_ht * qty, 2)
        line_remise = round(line_brut_ht * (discount_rate / Decimal('100')), 2)
        line_net_ht = line_brut_ht - line_remise
        line_tva = round(line_net_ht * (prod.taux_tva / Decimal('100')), 2)
        line_ttc = line_net_ht + line_tva

        line_margin = None
        is_below_cost = False
        if prod.prix_achat_ht is not None:
            line_margin = round(line_net_ht - (prod.prix_achat_ht * qty), 2)
            margin_covered += line_margin
            net_ht_covered += line_net_ht
            if line_margin < 0:
                is_below_cost = True
                below_cost_items.append(prod.designation)

        brut_ht += line_brut_ht
        remise_total += line_remise
        net_ht += line_net_ht
        tva_total += line_tva
        ttc_total += line_ttc
        items.append({
            'product': prod,
            'qty': qty,
            'line_brut_ht': line_brut_ht,
            'line_remise': line_remise,
            'line_net_ht': line_net_ht,
            'line_tva': line_tva,
            'line_ttc': line_ttc,
            'line_margin': line_margin,
            'is_below_cost': is_below_cost,
        })

    margin_pct = round((margin_covered / net_ht_covered) * Decimal('100'), 1) if net_ht_covered > 0 else None
    return {
        'items': items,
        'discount_rate': discount_rate,
        'brut_ht': brut_ht,
        'remise_total': remise_total,
        'net_ht': net_ht,
        'tva_total': tva_total,
        'ttc_total': ttc_total,
        'margin_covered': margin_covered,
        'net_ht_covered': net_ht_covered,
        'margin_pct': margin_pct,
        'below_cost_items': below_cost_items,
    }


def _get_or_create_client_customer(user):
    profile, _ = UserProfile.objects.get_or_create(user=user, defaults={'role': 'CLIENT'})
    if profile.customer is not None:
        return profile.customer
    full_name = (f"{user.first_name} {user.last_name}".strip()) or user.username
    reg_name, lat, lon = CITY_COORDS['Paris']
    cust = Customer.objects.create(
        code_client=f"USR-{user.pk:04d}-{uuid.uuid4().hex[:4].upper()}",
        nom_client=full_name,
        ville='Paris',
        region=reg_name,
        pays='France',
        latitude=lat,
        longitude=lon,
        segment_client='Particulier (Web)',
        est_identifie=True,
        email=user.email or '',
    )
    profile.customer = cust
    profile.save(update_fields=['customer'])
    return cust


def login_view(request):
    if request.user.is_authenticated:
        return redirect('finance:cockpit' if is_manager_or_admin(request.user) else 'shop:home')

    next_url = request.GET.get('next') or request.POST.get('next') or ''
    error = ''
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            if is_manager_or_admin(user):
                return redirect('finance:cockpit')
            return redirect('shop:home')
        error = "Identifiant ou mot de passe invalide."

    return render(request, 'shop/login.html', {
        'mode': 'login',
        'next': next_url,
        'error': error,
        'cities': list(CITY_COORDS.keys()),
    })


def register_view(request):
    if request.user.is_authenticated:
        return redirect('shop:home')

    reg_error = ''
    if request.method == 'POST':
        username = (request.POST.get('reg_username') or '').strip()
        full_name = (request.POST.get('reg_full_name') or '').strip() or username
        city = request.POST.get('reg_city', 'Paris')
        email = (request.POST.get('reg_email') or '').strip()
        password = request.POST.get('reg_password') or ''

        if len(username) < 3 or len(password) < 6:
            reg_error = "Le nom d'utilisateur (min. 3) ou le mot de passe (min. 6) est trop court."
        elif User.objects.filter(username=username).exists():
            reg_error = "Ce nom d'utilisateur est déjà utilisé."
        else:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    email=email,
                    first_name=full_name.split(' ')[0][:30],
                    last_name=' '.join(full_name.split(' ')[1:])[:150],
                    is_staff=False,
                    is_superuser=False,
                )
                reg_name, lat, lon = CITY_COORDS.get(city, CITY_COORDS['Paris'])
                cust = Customer.objects.create(
                    code_client=f"CLI-{uuid.uuid4().hex[:8].upper()}",
                    nom_client=full_name,
                    ville=city,
                    region=reg_name,
                    pays='France',
                    latitude=lat,
                    longitude=lon,
                    segment_client='Particulier (Web)',
                    est_identifie=True,
                    email=email,
                )
                UserProfile.objects.create(
                    user=user,
                    role='CLIENT',
                    customer=cust,
                    job_title='Client Boutique En Ligne',
                )
            login(request, user)
            messages.success(request, f"Bienvenue {full_name} ! Votre compte Client Boutique est activé.")
            return redirect('shop:home')

    return render(request, 'shop/login.html', {
        'mode': 'register',
        'reg_error': reg_error,
        'cities': list(CITY_COORDS.keys()),
    })


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "Vous avez été déconnecté.")
    return redirect('shop:login')


@login_required
def home(request):
    families = ProductFamily.objects.filter(historical_revenue_ttc__gt=0)[:8]
    featured = (
        Product.objects.select_related('family')
        .filter(prix_vente_ttc__gt=0, total_sold_ttc__gt=0)
        .order_by('-total_sold_ttc')[:8]
    )
    mgr = is_manager_or_admin(request.user)
    ctx = {
        'families': families,
        'featured': featured,
        'total_skus': Product.objects.count(),
    }
    if mgr:
        web_rev = Order.objects.filter(source='WEB_ECOMMERCE', est_chiffre_affaires_valide=True).aggregate(s=Sum('montant_ttc'))['s'] or Decimal('0')
        ctx.update({
            'recent_orders': Order.objects.select_related('customer').all()[:6],
            'total_customers': Customer.objects.count(),
            'web_orders_count': Order.objects.filter(source='WEB_ECOMMERCE').count(),
            'web_rev': web_rev,
        })
    return render(request, 'shop/home.html', ctx)


@login_required
def catalogue(request):
    qs = Product.objects.select_related('family').filter(prix_vente_ttc__gt=0)
    q = request.GET.get('q', '').strip()
    fam_slug = request.GET.get('family', '').strip()
    in_stock = request.GET.get('in_stock', '')
    cat_only = request.GET.get('catalog', '')
    sort = request.GET.get('sort', 'bestseller')

    if q:
        qs = qs.filter(Q(designation__icontains=q) | Q(code__icontains=q) | Q(brand__icontains=q))
    active_family = None
    if fam_slug:
        active_family = ProductFamily.objects.filter(slug=fam_slug).first()
        if active_family:
            qs = qs.filter(family=active_family)
    if in_stock == '1':
        qs = qs.filter(quantite_stock__gt=0)
    if cat_only == '1':
        qs = qs.filter(est_catalogue=True)

    sort_map = {
        'bestseller': '-total_sold_ttc',
        'price_asc': 'prix_vente_ttc',
        'price_desc': '-prix_vente_ttc',
        'name': 'designation',
    }
    qs = qs.order_by(sort_map.get(sort, '-total_sold_ttc'), 'designation')

    paginator = Paginator(qs, 24)
    page_obj = paginator.get_page(request.GET.get('page'))
    families = ProductFamily.objects.filter(sku_count__gt=0).order_by('-historical_revenue_ttc')

    return render(request, 'shop/catalogue.html', {
        'page_obj': page_obj,
        'families': families,
        'active_family': active_family,
        'q': q,
        'in_stock': in_stock,
        'cat_only': cat_only,
        'sort': sort,
    })


@login_required
def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related('family'), pk=pk)
    related = (
        Product.objects.filter(family=product.family, prix_vente_ttc__gt=0)
        .exclude(pk=product.pk)
        .order_by('-total_sold_ttc')[:4]
    )
    return render(request, 'shop/product_detail.html', {
        'product': product,
        'related': related,
    })


@login_required
@require_POST
def cart_add(request, pk):
    prod = get_object_or_404(Product, pk=pk)
    qty = max(1, int(request.POST.get('qty', 1) or 1))
    cart = request.session.get('cart', {})
    key = str(prod.pk)
    prev_qty = int(cart.get(key, {}).get('qty', 0))
    cart[key] = {'qty': prev_qty + qty, 'prix_ttc': str(prod.prix_vente_ttc)}
    request.session['cart'] = cart
    request.session.modified = True
    messages.success(request, f"« {prod.designation} » ajouté au panier ({qty}).")
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'shop:cart'
    return redirect(next_url)


@login_required
@require_POST
def cart_update(request, pk):
    cart = request.session.get('cart', {})
    key = str(pk)
    qty = int(request.POST.get('qty', 1) or 1)
    if key in cart:
        if qty <= 0:
            del cart[key]
        else:
            cart[key]['qty'] = qty
        request.session['cart'] = cart
        request.session.modified = True
    return redirect('shop:cart')


@login_required
@require_POST
def cart_remove(request, pk):
    cart = request.session.get('cart', {})
    cart.pop(str(pk), None)
    request.session['cart'] = cart
    request.session.modified = True
    return redirect('shop:cart')


@login_required
@require_POST
def cart_discount(request):
    if not is_manager_or_admin(request.user):
        messages.warning(request, "Les remises manuelles sont réservées aux Managers / Administrateurs.")
        return redirect('shop:cart')
    try:
        disc = Decimal(str(request.POST.get('discount_rate', '0') or '0'))
    except Exception:
        disc = Decimal('0')
    disc = max(Decimal('0'), min(Decimal('30'), disc))
    request.session['cart_discount'] = str(disc)
    request.session.modified = True
    return redirect('shop:cart')


@login_required
@require_POST
def cart_clear(request):
    request.session['cart'] = {}
    request.session['cart_discount'] = '0'
    request.session.modified = True
    return redirect('shop:cart')


@login_required
def cart_view(request):
    details = _compute_cart_details(request)
    return render(request, 'shop/cart.html', details)


@login_required
def checkout(request):
    details = _compute_cart_details(request)
    if not details['items']:
        messages.warning(request, "Votre panier est vide. Ajoutez des produits avant de valider la commande.")
        return redirect('shop:catalogue')

    mgr = is_manager_or_admin(request.user)
    customers = Customer.objects.filter(est_identifie=True).order_by('-historical_revenue_ttc', 'nom_client') if mgr else Customer.objects.none()
    pos_customer = Customer.objects.filter(code_client='CL0002').first() if mgr else None
    client_customer = None if mgr else _get_or_create_client_customer(request.user)

    if request.method == 'POST':
        if mgr:
            cust_mode = request.POST.get('customer_mode', 'existing')
            doc_type = request.POST.get('doc_type', 'FactureClient')
            payment_mode = request.POST.get('payment_mode', 'Carte Bancaire')
            caisse_name = request.POST.get('caisse_name', 'Caisse 3')
        else:
            cust_mode = 'self_client'
            doc_type = 'FactureClient'
            payment_mode = request.POST.get('payment_mode', 'Carte Bancaire')
            if payment_mode not in ('Carte Bancaire', 'Virement / Autre', 'Espèces'):
                payment_mode = 'Carte Bancaire'
            caisse_name = 'Hors Caisse'
        notes = request.POST.get('notes', '').strip()

        with transaction.atomic():
            if not mgr:
                cust = client_customer
            elif cust_mode == 'new':
                new_name = (request.POST.get('new_name') or '').strip() or 'Client Web Pharmacie'
                new_city = request.POST.get('new_city', 'Paris')
                new_email = (request.POST.get('new_email') or '').strip()
                reg_name, lat, lon = CITY_COORDS.get(new_city, ('Île-de-France', Decimal('48.8566'), Decimal('2.3522')))
                cust = Customer.objects.create(
                    code_client=f"WEB-{uuid.uuid4().hex[:8].upper()}",
                    nom_client=new_name,
                    ville=new_city,
                    region=reg_name,
                    pays='France',
                    latitude=lat,
                    longitude=lon,
                    segment_client='Particulier (Web)',
                    est_identifie=True,
                    email=new_email,
                )
            elif cust_mode == 'pos' and pos_customer:
                cust = pos_customer
            else:
                cid = request.POST.get('customer_id')
                cust = get_object_or_404(Customer, pk=cid) if cid else (pos_customer or customers.first())

            order_num = f"FV-WEB-{timezone.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
            is_credit = (payment_mode == 'Crédit Client')
            order = Order.objects.create(
                order_number=order_num,
                customer=cust,
                created_by=request.user,
                doc_type=doc_type,
                payment_mode=payment_mode,
                caisse_name=caisse_name,
                discount_rate=details['discount_rate'],
                montant_brut_ht=details['brut_ht'],
                montant_remise=details['remise_total'],
                montant_net_ht=details['net_ht'],
                montant_tva=details['tva_total'],
                montant_ttc=details['ttc_total'],
                marge_brute_catalog=details['margin_covered'] if details['net_ht_covered'] > 0 else None,
                est_chiffre_affaires_valide=True,
                status='EN_ATTENTE' if is_credit else 'PAYE',
                source='WEB_ECOMMERCE',
                notes=notes,
            )

            for row in details['items']:
                p = row['product']
                OrderItem.objects.create(
                    order=order,
                    product=p,
                    designation_snapshot=p.designation,
                    quantite=Decimal(row['qty']),
                    prix_unitaire_ht=p.prix_vente_ht,
                    prix_achat_ht=p.prix_achat_ht,
                    taux_tva=p.taux_tva,
                    taux_remise=details['discount_rate'],
                    montant_brut_ht=row['line_brut_ht'],
                    montant_remise=row['line_remise'],
                    montant_net_ht=row['line_net_ht'],
                    montant_tva=row['line_tva'],
                    montant_ttc=row['line_ttc'],
                    marge_brute=row['line_margin'],
                )
                if p.quantite_stock >= row['qty']:
                    p.quantite_stock -= Decimal(row['qty'])
                p.total_sold_qty += Decimal(row['qty'])
                p.total_sold_ttc += row['line_ttc']
                p.save(update_fields=['quantite_stock', 'total_sold_qty', 'total_sold_ttc'])

            # Update Customer revenue & balance
            cust.historical_orders += 1
            cust.historical_revenue_ttc += details['ttc_total']
            if is_credit:
                cust.solde_actuel += Decimal(details['ttc_total'])
            cust.save(update_fields=['historical_orders', 'historical_revenue_ttc', 'solde_actuel'])

            # Atomic Financial Integration: Payment + Treasury Movement (if not Deferred Credit)
            if not is_credit:
                PaymentRecord.objects.create(
                    payment_id=f"PAY-WEB-{uuid.uuid4().hex[:10].upper()}",
                    payment_date=timezone.localdate(),
                    customer=cust,
                    order=order,
                    payment_mode=payment_mode,
                    montant=details['ttc_total'],
                    montant_utilise=details['ttc_total'],
                    est_achat=False,
                    type_paiement='Encaissement Client',
                    est_dans_tresorerie=True,
                    reference=order_num,
                    source='WEB_ECOMMERCE',
                )
                TreasuryMovement.objects.create(
                    treasury_payment_id=str(uuid.uuid4()).upper(),
                    movement_date=timezone.localdate(),
                    caisse_name=caisse_name,
                    payment_mode=payment_mode,
                    customer=cust,
                    order=order,
                    montant=details['ttc_total'],
                    type_operation='Vente (Encaissement)',
                    est_achat=False,
                    est_operation_caisse=(caisse_name != 'Hors Caisse'),
                    description=f"Commande E-Commerce {order_num} — {cust.nom_client}",
                    reference=order_num,
                    source='WEB_ECOMMERCE',
                )

            request.session['cart'] = {}
            request.session['cart_discount'] = '0'
            request.session.modified = True

        messages.success(request, f"Commande {order_num} validée et enregistrée dans le module Finance & Trésorerie !")
        return redirect('shop:invoice_detail', order_number=order_num)

    return render(request, 'shop/checkout.html', {
        **details,
        'customers': customers,
        'pos_customer': pos_customer,
        'client_customer': client_customer,
        'cities': list(CITY_COORDS.keys()),
    })


@login_required
def invoice_detail(request, order_number):
    order = get_object_or_404(Order.objects.select_related('customer').prefetch_related('items__product'), order_number=order_number)
    if not is_manager_or_admin(request.user):
        profile = getattr(request.user, 'profile', None)
        owns_by_user = order.created_by_id == request.user.id
        owns_by_customer = bool(profile and profile.customer_id and order.customer_id == profile.customer_id)
        if not (owns_by_user or owns_by_customer):
            return render(request, '403_role.html', status=403)
    return render(request, 'shop/invoice.html', {'order': order})


@login_required
def orders_list(request):
    mgr = is_manager_or_admin(request.user)
    source_filter = request.GET.get('source', '')
    qs = Order.objects.select_related('customer').all()
    if not mgr:
        profile = getattr(request.user, 'profile', None)
        if profile and profile.customer_id:
            qs = qs.filter(Q(created_by=request.user) | Q(customer_id=profile.customer_id))
        else:
            qs = qs.filter(created_by=request.user)
        source_filter = ''
    elif source_filter in ('WEB_ECOMMERCE', 'DW_IMPORT'):
        qs = qs.filter(source=source_filter)
    paginator = Paginator(qs, 25)
    return render(request, 'shop/orders.html', {
        'page_obj': paginator.get_page(request.GET.get('page')),
        'source_filter': source_filter,
        'web_count': qs.filter(source='WEB_ECOMMERCE').count() if not mgr else Order.objects.filter(source='WEB_ECOMMERCE').count(),
        'dw_count': 0 if not mgr else Order.objects.filter(source='DW_IMPORT').count(),
    })


@manager_required
def presentation_view(request):
    return render(request, 'shop/presentation.html', {
        'total_products': Product.objects.count(),
        'total_customers': Customer.objects.count(),
        'total_treasury': TreasuryMovement.objects.count(),
        'total_flagged': TreasuryMovement.objects.exclude(audit_flag='Normal').count(),
    })
