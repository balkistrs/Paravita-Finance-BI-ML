from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from shop.models import Customer, UserProfile


DEMO_ACCOUNTS = [
    {
        'username': 'balkis.admin',
        'password': 'PharmaAdmin2025!',
        'first_name': 'Balkis',
        'last_name': 'Trabelsi',
        'email': 'balkis.admin@paravita.fr',
        'role': 'ADMIN',
        'is_staff': True,
        'is_superuser': True,
        'job_title': 'Administratrice BI & Data Warehouse',
        'customer_code': None,
    },
    {
        'username': 'manager.finance',
        'password': 'FinanceMgr2025!',
        'first_name': 'Paravita',
        'last_name': 'Finance',
        'email': 'manager.finance@paravita.fr',
        'role': 'MANAGER',
        'is_staff': True,
        'is_superuser': False,
        'job_title': 'Directrice Financière & Audit',
        'customer_code': None,
    },
    {
        'username': 'client.demo',
        'password': 'ClientShop2025!',
        'first_name': 'Claire',
        'last_name': 'Martin',
        'email': 'claire.martin@client.fr',
        'role': 'CLIENT',
        'is_staff': False,
        'is_superuser': False,
        'job_title': 'Cliente Boutique En Ligne',
        'customer_code': 'CL0003',
    },
]


class Command(BaseCommand):
    help = 'Crée ou met à jour les comptes Admin, Manager Finance et Client Boutique pour Paravita.'

    def handle(self, *args, **options):
        for spec in DEMO_ACCOUNTS:
            user, created = User.objects.get_or_create(
                username=spec['username'],
                defaults={
                    'first_name': spec['first_name'],
                    'last_name': spec['last_name'],
                    'email': spec['email'],
                    'is_staff': spec['is_staff'],
                    'is_superuser': spec['is_superuser'],
                },
            )
            user.first_name = spec['first_name']
            user.last_name = spec['last_name']
            user.email = spec['email']
            user.is_staff = spec['is_staff']
            user.is_superuser = spec['is_superuser']
            user.set_password(spec['password'])
            user.save()

            cust = None
            if spec['customer_code']:
                cust = Customer.objects.filter(code_client=spec['customer_code']).first()
            elif spec['role'] == 'CLIENT':
                cust = Customer.objects.filter(est_identifie=True).first()

            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = spec['role']
            profile.job_title = spec['job_title']
            if cust:
                profile.customer = cust
            profile.save()
            self.stdout.write(self.style.SUCCESS(f"Compte prêt : {user.username} -> {profile.role}"))
