"""
django_app/e_com/urls.py
Root URL configuration for the E-COM project.
"""

from django.urls import path, include

urlpatterns = [
    path("api/v1/", include("api.urls")),
]
