"""
django_app/api/urls.py
URL routes for the E-commerce Prediction API.
"""

from django.urls import path
from .views import (
    PredictView,
    BatchPredictView,
    FeedbackView,
    HealthView,
    ModelInfoView,
    PredictionLogsView,
    StatsView,
)

app_name = "api"

urlpatterns = [
    # Core prediction
    path("predict/",         PredictView.as_view(),      name="predict"),
    path("predict/batch/",   BatchPredictView.as_view(), name="batch-predict"),

    # Feedback loop
    path("feedback/",        FeedbackView.as_view(),     name="feedback"),

    # Monitoring
    path("health/",          HealthView.as_view(),       name="health"),
    path("model/info/",      ModelInfoView.as_view(),    name="model-info"),
    path("logs/",            PredictionLogsView.as_view(),name="logs"),
    path("stats/",           StatsView.as_view(),        name="stats"),
]
