from django.contrib import admin
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home),
    path("api/<str:op>", views.api),
    path("verify/<str:uid>/<str:token>/", views.account_page, {"mode": "verify"}, name="verify"),
    path("reset/<str:uid>/<str:token>/", views.account_page, {"mode": "reset"}, name="reset"),
    path("transcript/<int:pk>/<str:fmt>", views.transcript_download),
    path("meeting/<int:pk>.ics", views.meeting_ics),
    path("health", views.health),
    path("admin/", admin.site.urls),
]
