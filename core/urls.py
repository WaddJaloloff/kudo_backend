from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .bot_views import xarita
from .payme import payme_endpoint
from .views import AvtomobilViewSet, CheckoutHolatView, CheckoutView, MahsulotKategoriyaViewSet, MahsulotViewSet

router = DefaultRouter()
router.register(r'avtomobillar', AvtomobilViewSet, basename='avtomobil')
router.register(r'mahsulot-kategoriyalar', MahsulotKategoriyaViewSet, basename='mahsulot-kategoriya')
router.register(r'products', MahsulotViewSet, basename='mahsulot')

urlpatterns = [
    path('', include(router.urls)),
    path('checkout/', CheckoutView.as_view(), name='checkout'),
    path('checkout/<str:token>/', CheckoutHolatView.as_view(), name='checkout-holat'),
    path('payme/', payme_endpoint, name='payme'),
    path('bot/xarita/', xarita, name='bot-xarita'),
]
