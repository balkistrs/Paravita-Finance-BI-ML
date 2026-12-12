from decimal import Decimal
from .permissions import get_user_role, is_manager_or_admin


def cart_summary(request):
    cart = request.session.get('cart', {})
    total_qty = sum(int(item.get('qty', 0)) for item in cart.values())
    total_ttc = sum(
        Decimal(str(item.get('prix_ttc', '0'))) * Decimal(str(item.get('qty', 0)))
        for item in cart.values()
    )
    role_code = get_user_role(request.user)
    role_labels = {
        'ADMIN': 'Administrateur',
        'MANAGER': 'Manager Finance',
        'CLIENT': 'Client Boutique',
        'ANONYMOUS': 'Invité',
    }
    return {
        'cart_count': total_qty,
        'cart_total_ttc': total_ttc,
        'is_finance_manager': is_manager_or_admin(request.user),
        'user_role_code': role_code,
        'user_role_label': role_labels.get(role_code, 'Client Boutique'),
    }
