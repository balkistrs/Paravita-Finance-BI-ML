from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from shop.models import Customer, Order, Product, ProductFamily, UserProfile
from finance.models import MonthlySnapshot, PaymentRecord, TreasuryMovement


class PharmaFlowEndToEndTests(TestCase):
    def setUp(self):
        self.fam = ProductFamily.objects.create(
            name='TOILETTE', slug='toilette', historical_revenue_ttc=Decimal('1000.00'), sku_count=1
        )
        self.prod = Product.objects.create(
            code='SKU-TEST-1',
            designation='Crème Hydratante Test',
            family=self.fam,
            brand='PharmaLab',
            prix_achat_ht=Decimal('8.000'),
            prix_vente_ht=Decimal('10.000'),
            taux_tva=Decimal('20.00'),
            prix_vente_ttc=Decimal('12.000'),
            quantite_stock=Decimal('50.00'),
            total_sold_ttc=Decimal('120.00'),
        )
        self.cust = Customer.objects.create(
            code_client='CL-TEST-1',
            nom_client='Camille Robert',
            ville='Paris',
            region='Île-de-France',
            latitude=Decimal('48.8566'),
            longitude=Decimal('2.3522'),
            est_identifie=True,
        )
        self.other_cust = Customer.objects.create(
            code_client='CL-TEST-2',
            nom_client='Julien Moreau',
            ville='Lyon',
            region='Auvergne-Rhône-Alpes',
            latitude=Decimal('45.7640'),
            longitude=Decimal('4.8357'),
            est_identifie=True,
        )
        MonthlySnapshot.objects.create(
            annee_mois='2025-04',
            revenue_ttc=Decimal('120.00'),
            revenue_ht=Decimal('100.00'),
            collected_payments=Decimal('120.00'),
            cash_inflows=Decimal('120.00'),
            cash_outflows=Decimal('40.00'),
            gross_margin_covered=Decimal('20.00'),
            revenue_ht_covered=Decimal('100.00'),
            sales_count=1,
        )

        self.manager_user = User.objects.create_user(
            username='mgr_test', password='Secret123!', is_staff=True
        )
        UserProfile.objects.create(user=self.manager_user, role='MANAGER')

        self.client_user = User.objects.create_user(
            username='cli_test', password='Secret123!', is_staff=False
        )
        UserProfile.objects.create(user=self.client_user, role='CLIENT', customer=self.cust)

    def test_anonymous_redirects_to_login_welcome_page(self):
        resp_login = self.client.get(reverse('shop:login'))
        self.assertEqual(resp_login.status_code, 200)
        self.assertContains(resp_login, 'Connexion au Portail')

        for name in ('shop:home', 'finance:cockpit', 'finance:risk_ai', 'finance:failure_report'):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302, f"Expected redirect to login for {name}")
            self.assertIn('/login/', resp['Location'])

    def test_client_cannot_access_finance_or_other_invoices(self):
        other_order = Order.objects.create(
            order_number='FV-OTHER-01',
            customer=self.other_cust,
            montant_ttc=Decimal('6200.00'),
            source='DW_IMPORT',
        )
        self.client.force_login(self.client_user)

        # Client can browse shop
        home_resp = self.client.get(reverse('shop:home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertNotContains(home_resp, 'Pilotage Financier')

        prod_resp = self.client.get(reverse('shop:product_detail', args=[self.prod.pk]))
        self.assertEqual(prod_resp.status_code, 200)
        self.assertNotContains(prod_resp, "Coût d'achat catalogue")

        cat_resp = self.client.get(reverse('shop:catalogue'))
        self.assertEqual(cat_resp.status_code, 200)
        self.assertNotContains(cat_resp, "Avec coût catalogue")
        self.assertNotContains(cat_resp, "Marge ")

        # Client CANNOT open finance, risk AI, failure report, presentation, or another user's invoice
        for name in (
            'finance:cockpit', 'finance:treasury', 'finance:margins',
            'finance:geography', 'finance:powerbi_gallery', 'finance:ml_bi',
            'finance:risk_ai', 'finance:failure_report', 'finance:data_entry',
            'finance:export_ml_powerbi', 'finance:api_risk_summary', 'shop:presentation',
        ):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 403, f"Client must get 403 on {name}")

        r_svg_blocked = self.client.get(reverse('finance:bi_chart_svg', args=['p01_rev_vs_pay']))
        self.assertEqual(r_svg_blocked.status_code, 403)
        r_code_blocked = self.client.get(reverse('finance:bi_chart_code', args=['p01_rev_vs_pay']))
        self.assertEqual(r_code_blocked.status_code, 403)
        self.assertEqual(self.client.get(reverse('finance:python_bi')).status_code, 403)

        r_other_inv = self.client.get(reverse('shop:invoice_detail', args=[other_order.order_number]))
        self.assertEqual(r_other_inv.status_code, 403)

        # Client's orders_list does not include other_order
        r_orders = self.client.get(reverse('shop:orders_list'))
        self.assertEqual(r_orders.status_code, 200)
        self.assertNotContains(r_orders, 'FV-OTHER-01')

    def test_client_registration_always_assigns_client_role(self):
        resp = self.client.post(reverse('shop:register'), {
            'reg_username': 'newbuyer',
            'reg_full_name': 'Alice Martin',
            'reg_city': 'Lyon',
            'reg_email': 'alice@example.fr',
            'reg_password': 'Password123!',
        })
        self.assertEqual(resp.status_code, 302)
        u = User.objects.get(username='newbuyer')
        self.assertEqual(u.profile.role, 'CLIENT')
        self.assertFalse(u.is_staff)
        # Newly registered user must still be blocked from finance
        self.assertEqual(self.client.get(reverse('finance:cockpit')).status_code, 403)

    def test_all_manager_pages_return_200(self):
        self.client.force_login(self.manager_user)
        urls = [
            reverse('shop:home'),
            reverse('shop:catalogue'),
            reverse('shop:product_detail', args=[self.prod.pk]),
            reverse('shop:cart'),
            reverse('shop:orders_list'),
            reverse('shop:presentation'),
            reverse('finance:cockpit'),
            reverse('finance:treasury'),
            reverse('finance:margins'),
            reverse('finance:geography'),
            reverse('finance:powerbi_gallery'),
            reverse('finance:python_bi'),
            reverse('finance:python_bi_img', args=['py_01_rev_vs_pay']),
            reverse('finance:ml_bi'),
            reverse('finance:risk_ai'),
            reverse('finance:failure_report'),
            reverse('finance:data_entry'),
            reverse('finance:api_summary'),
            reverse('finance:api_bi_charts'),
            reverse('finance:api_risk_summary'),
        ]
        for u in urls:
            resp = self.client.get(u)
            self.assertEqual(resp.status_code, 200, f"Failed on {u}")

        cockpit_resp = self.client.get(reverse('finance:cockpit'))
        self.assertContains(cockpit_resp, 'Partie BI')
        self.assertContains(cockpit_resp, 'Pilotage Prédictif')
        self.assertContains(cockpit_resp, 'Rapport CFO &amp; Données')
        self.assertContains(cockpit_resp, 'bi-desc')
        self.assertContains(cockpit_resp, reverse('finance:bi_chart_svg', args=['p01_rev_vs_pay']))
        self.assertNotContains(cockpit_resp, '<canvas')
        self.assertNotContains(cockpit_resp, 'Boutique Parapharmacie')

        for bi_url in (reverse('finance:treasury'), reverse('finance:margins'), reverse('finance:geography')):
            bi_resp = self.client.get(bi_url)
            self.assertContains(bi_resp, '/finance/bi-chart/')
            self.assertNotContains(bi_resp, '<canvas')

    def test_cart_checkout_creates_order_payment_and_high_value_audit(self):
        self.client.force_login(self.manager_user)
        # Add 500 units * 12 TTC = 6000 TTC -> triggers Montant Élevé (>= 5 000)
        self.client.post(reverse('shop:cart_add', args=[self.prod.pk]), {'qty': 500})
        resp = self.client.post(reverse('shop:checkout'), {
            'customer_mode': 'existing',
            'customer_id': self.cust.pk,
            'doc_type': 'FactureClient',
            'payment_mode': 'Carte Bancaire',
            'caisse_name': 'Caisse 3',
        })
        self.assertEqual(resp.status_code, 302)
        order = Order.objects.get(source='WEB_ECOMMERCE')
        self.assertEqual(order.montant_ttc, Decimal('6000.00'))
        self.assertEqual(order.marge_brute_catalog, Decimal('1000.00'))
        self.assertEqual(PaymentRecord.objects.filter(order=order).count(), 1)
        mv = TreasuryMovement.objects.get(order=order)
        self.assertEqual(mv.audit_flag, 'Montant Élevé (>= 5 000)')

    def test_treasury_cancel_toggle_updates_audit_flag(self):
        self.client.force_login(self.manager_user)
        mv = TreasuryMovement.objects.create(
            treasury_payment_id='TEST-MV-1',
            montant=Decimal('150.00'),
            type_operation='Vente (Encaissement)',
            source='MANUEL',
        )
        self.assertEqual(mv.audit_flag, 'Normal')
        self.client.post(reverse('finance:toggle_treasury_cancel', args=[mv.pk]))
        mv.refresh_from_db()
        self.assertTrue(mv.est_supprime)
        self.assertEqual(mv.audit_flag, 'Annulé / Supprimé')

    def test_invoice_url_supports_slashes_in_dw_order_number(self):
        self.client.force_login(self.manager_user)
        dw_order = Order.objects.create(
            order_number='FV0059/24',
            customer=self.cust,
            montant_ttc=Decimal('120.00'),
            source='DW_IMPORT',
        )
        resp = self.client.get(reverse('shop:invoice_detail', args=[dw_order.order_number]))
        self.assertEqual(resp.status_code, 200)

    def test_ai_financial_risk_study_and_failure_report_for_manager(self):
        self.client.force_login(self.manager_user)
        for idx in range(24):
            TreasuryMovement.objects.create(
                treasury_payment_id=f'TEST-AI-{idx}',
                montant=Decimal('5500.00') if idx % 6 == 0 else Decimal('85.50'),
                type_operation='Vente (Encaissement)',
                caisse_name='Hors Caisse' if idx % 6 == 0 else 'Caisse 3',
                payment_mode='Virement' if idx % 6 == 0 else 'Espèces',
                est_operation_caisse=(idx % 6 != 0),
                est_supprime=(idx % 6 == 0),
                source='DW_IMPORT',
            )
        Order.objects.create(
            order_number='FV-RISK-NEG',
            customer=self.cust,
            montant_ttc=Decimal('6400.00'),
            marge_brute_catalog=Decimal('-120.00'),
            discount_rate=Decimal('20.00'),
            status='EN_ATTENTE',
            source='WEB_ECOMMERCE',
        )
        resp = self.client.get(reverse('finance:risk_ai'), {'retrain': '1'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Indice Global de Faille Financière')

        rep_resp = self.client.get(reverse('finance:failure_report'))
        self.assertEqual(rep_resp.status_code, 200)
        self.assertContains(rep_resp, 'FV-RISK-NEG')
        self.assertContains(rep_resp, 'Marge négative')

    def test_dynamic_bi_charts_update_on_new_order_and_customer(self):
        self.client.force_login(self.manager_user)
        before = self.client.get(reverse('finance:api_bi_charts')).json()
        rev_before = before['bi']['total_rev_ttc']

        # Create a new order + new customer in Nice via checkout
        self.client.post(reverse('shop:cart_add', args=[self.prod.pk]), {'qty': 10})
        self.client.post(reverse('shop:checkout'), {
            'customer_mode': 'new',
            'new_name': 'Parapharmacie Côte d Azur',
            'new_city': 'Nice',
            'doc_type': 'FactureClient',
            'payment_mode': 'Carte Bancaire',
            'caisse_name': 'Caisse 6',
        })

        after = self.client.get(reverse('finance:api_bi_charts')).json()
        self.assertGreater(after['bi']['total_rev_ttc'], rev_before)
        cities = [g['ville'] for g in after['bi']['geo_points']]
        self.assertIn('Nice', cities)
        caisses = [c['caisse'] for c in after['bi']['caisse_io']]
        self.assertIn('Caisse 6', caisses)
        self.assertGreater(after['risk']['client_liq']['total_customers'], before['risk']['client_liq']['total_customers'])

    def test_data_entry_view_creates_customer_product_order_treasury_and_updates_bi(self):
        self.client.force_login(self.manager_user)
        before = self.client.get(reverse('finance:api_bi_charts')).json()

        # 1. Add Customer in Marseille
        r_cust = self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'customer',
            'nom_client': 'Pharmacie Phocéenne',
            'ville': 'Marseille',
            'segment_client': 'Officine Partenaire',
            'solde_actuel': '150.00',
            'email': 'contact@phoceenne.fr',
        })
        self.assertEqual(r_cust.status_code, 302)
        new_cust = Customer.objects.get(nom_client='Pharmacie Phocéenne')

        # 2. Add Product
        r_prod = self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'product',
            'designation': 'Baume Réparateur Dataset',
            'family_id': self.fam.pk,
            'brand': 'NuxDerm',
            'prix_achat_ht': '6.00',
            'prix_vente_ht': '15.00',
            'taux_tva': '20.00',
            'quantite_stock': '40',
        })
        self.assertEqual(r_prod.status_code, 302)
        new_prod = Product.objects.get(designation='Baume Réparateur Dataset')

        # 3. Add Order / Facture
        r_ord = self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'order',
            'customer_id': new_cust.pk,
            'product_id': new_prod.pk,
            'quantite': '5',
            'discount_rate': '0',
            'doc_type': 'FactureClient',
            'payment_mode': 'Carte Bancaire',
            'caisse_name': 'Caisse 7',
        })
        self.assertEqual(r_ord.status_code, 302)

        # 4. Add Treasury movement
        r_tr = self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'treasury',
            'type_operation': 'Achat (Décaissement)',
            'montant': '300.00',
            'caisse_name': 'Hors Caisse',
            'payment_mode': 'Virement / Autre',
            'est_supprime': '0',
            'description': 'Achat labo dataset',
        })
        self.assertEqual(r_tr.status_code, 302)

        after = self.client.get(reverse('finance:api_bi_charts')).json()
        self.assertGreater(after['bi']['total_rev_ttc'], before['bi']['total_rev_ttc'])
        self.assertIn('Marseille', [g['ville'] for g in after['bi']['geo_points']])
        self.assertIn('Caisse 7', [c['caisse'] for c in after['bi']['caisse_io']])

        # Export direct vers Power BI (CSV + TMDL)
        r_csv = self.client.get(reverse('finance:export_ml_powerbi'), {'fmt': 'csv'})
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn('Notebook_Supervised', r_csv.content.decode('utf-8'))

        r_tmdl = self.client.get(reverse('finance:export_ml_powerbi'), {'fmt': 'tmdl'})
        self.assertEqual(r_tmdl.status_code, 200)
        self.assertIn('table ML_Failure_Study', r_tmdl.content.decode('utf-8'))

    def test_bi_svg_charts_update_dynamically_on_add_edit_delete(self):
        self.client.force_login(self.manager_user)

        svg_map_0 = self.client.get(reverse('finance:bi_chart_svg', args=['p01_france_map']))
        self.assertEqual(svg_map_0.status_code, 200)
        self.assertEqual(svg_map_0['Content-Type'], 'image/svg+xml; charset=utf-8')
        self.assertNotIn('Toulouse', svg_map_0.content.decode('utf-8'))

        # 1. AJOUT Client (Toulouse) + Produit + Facture
        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'customer',
            'nom_client': 'Officine Capitole',
            'ville': 'Toulouse',
            'segment_client': 'Clinique / Grossiste',
            'solde_actuel': '0',
        })
        cust = Customer.objects.get(nom_client='Officine Capitole')

        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'product',
            'designation': 'Sérum Dynamique SVG',
            'family_id': self.fam.pk,
            'prix_achat_ht': '8.00',
            'prix_vente_ht': '20.00',
            'taux_tva': '20.00',
            'quantite_stock': '50',
        })
        prod = Product.objects.get(designation='Sérum Dynamique SVG')

        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'order',
            'customer_id': cust.pk,
            'product_id': prod.pk,
            'quantite': '4',
            'discount_rate': '0',
            'payment_mode': 'Carte Bancaire',
            'caisse_name': 'Caisse 4',
        })
        order = Order.objects.get(customer=cust)

        svg_map_add = self.client.get(reverse('finance:bi_chart_svg', args=['p01_france_map'])).content.decode('utf-8')
        svg_prod_add = self.client.get(reverse('finance:bi_chart_svg', args=['p01_top8_prods'])).content.decode('utf-8')
        self.assertIn('Toulouse', svg_map_add)
        self.assertIn('Sérum Dynamique SVG', svg_prod_add)

        # 2. MODIFICATION Client (Toulouse -> Lille) + Facture (qté 4 -> 10) + Trésorerie
        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'customer_edit',
            'pk': cust.pk,
            'nom_client': 'Officine Lille Flandres',
            'ville': 'Lille',
            'segment_client': 'Clinique / Grossiste',
            'solde_actuel': '0',
            'historical_revenue_ttc': str(cust.historical_revenue_ttc),
        })
        svg_map_edit = self.client.get(reverse('finance:bi_chart_svg', args=['p01_france_map'])).content.decode('utf-8')
        self.assertIn('Lille', svg_map_edit)

        old_rev = self.client.get(reverse('finance:api_bi_charts')).json()['bi']['total_rev_ttc']
        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'order_edit',
            'pk': order.pk,
            'quantite': '10',
            'discount_rate': '0',
            'payment_mode': 'Carte Bancaire',
            'caisse_name': 'Caisse 4',
        })
        new_rev = self.client.get(reverse('finance:api_bi_charts')).json()['bi']['total_rev_ttc']
        self.assertGreater(new_rev, old_rev)

        # Trésorerie Add -> Edit (Annulé) -> Delete updates p04_audit_rules
        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'treasury',
            'type_operation': 'Vente (Encaissement)',
            'montant': '250.00',
            'caisse_name': 'Caisse 4',
            'payment_mode': 'Espèces',
            'est_supprime': '0',
            'description': 'Test SVG Audit',
        })
        mv = TreasuryMovement.objects.get(description='Test SVG Audit')
        self.client.post(reverse('finance:data_entry'), {
            'entry_kind': 'treasury_edit',
            'pk': mv.pk,
            'type_operation': 'Vente (Encaissement)',
            'montant': '250.00',
            'caisse_name': 'Caisse 4',
            'payment_mode': 'Espèces',
            'est_supprime': '1',
        })
        svg_audit = self.client.get(reverse('finance:bi_chart_svg', args=['p04_audit_rules'])).content.decode('utf-8')
        self.assertIn('Annulé / Supprimé', svg_audit)
        self.client.post(reverse('finance:data_entry'), {'entry_kind': 'treasury_delete', 'pk': mv.pk})
        self.assertFalse(TreasuryMovement.objects.filter(pk=mv.pk).exists())

        # 3. SUPPRESSION Facture -> Produit -> Client
        self.client.post(reverse('finance:data_entry'), {'entry_kind': 'order_delete', 'pk': order.pk})
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())
        self.client.post(reverse('finance:data_entry'), {'entry_kind': 'product_delete', 'pk': prod.pk})
        self.assertFalse(Product.objects.filter(pk=prod.pk).exists())
        self.client.post(reverse('finance:data_entry'), {'entry_kind': 'customer_delete', 'pk': cust.pk})
        self.assertFalse(Customer.objects.filter(pk=cust.pk).exists())
        svg_map_del = self.client.get(reverse('finance:bi_chart_svg', args=['p01_france_map'])).content.decode('utf-8')
        self.assertNotIn('Lille', svg_map_del)

    def test_bi_chart_python_code_endpoint_returns_real_source_for_each_chart(self):
        self.client.force_login(self.manager_user)
        for cid in ('p01_rev_vs_pay', 'p05_waterfall', 'p04_audit_rules', 'p01_full', 'mlLiveRiskModels', 'nbSupBench'):
            resp = self.client.get(reverse('finance:bi_chart_code', args=[cid]))
            self.assertEqual(resp.status_code, 200, f"Code endpoint failed on {cid}")
            payload = resp.json()
            self.assertEqual(payload['chart_id'], cid)
            self.assertIn('def ', payload['data_code'])
            self.assertIn('def ', payload['render_code'])
            self.assertTrue(len(payload['dax_code']) > 5)
