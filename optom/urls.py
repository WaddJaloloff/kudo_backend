from django.urls import path

from . import tolov, views

urlpatterns = [
    path("kirish/", views.KirishView.as_view(), name="optom-kirish"),
    path("katalog/", views.KatalogView.as_view(), name="optom-katalog"),
    path("arizalar/", views.ArizalarView.as_view(), name="optom-arizalar"),
    path("arizalar/<int:pk>/", views.ArizaView.as_view(), name="optom-ariza"),
    path("arizalar/<int:pk>/taklif/<int:qator_id>/olib-tashlash/", views.TaklifOlibTashlashView.as_view(),
         name="optom-taklif-olib-tashlash"),
    path("arizalar/<int:pk>/<str:amal>/", views.ArizaView.as_view(), name="optom-ariza-amal"),
    path("payme/", tolov.payme_endpoint, name="optom-payme"),
    path("uzum/<str:amal>", tolov.uzum_endpoint),
    path("uzum/<str:amal>/", tolov.uzum_endpoint, name="optom-uzum"),
]
