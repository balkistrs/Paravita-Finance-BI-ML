from django.urls import path
from . import views

app_name = 'shop'

urlpatterns = [
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('', views.home, name='home'),
    path('catalogue/', views.catalogue, name='catalogue'),
    path('product/<int:pk>/', views.product_detail, name='product_detail'),
    path('cart/', views.cart_view, name='cart'),
    path('cart/add/<int:pk>/', views.cart_add, name='cart_add'),
    path('cart/update/<int:pk>/', views.cart_update, name='cart_update'),
    path('cart/remove/<int:pk>/', views.cart_remove, name='cart_remove'),
    path('cart/discount/', views.cart_discount, name='cart_discount'),
    path('cart/clear/', views.cart_clear, name='cart_clear'),
    path('checkout/', views.checkout, name='checkout'),
    path('invoice/<path:order_number>/', views.invoice_detail, name='invoice_detail'),
    path('orders/', views.orders_list, name='orders_list'),
    path('presentation/', views.presentation_view, name='presentation'),
]
