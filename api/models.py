"""
django_app/api/models.py
Stores every prediction request + result for audit and retraining.
"""

from django.db import models


class PredictionLog(models.Model):
    """
    Logs every single prediction made through the API.
    Useful for monitoring, drift detection, and feedback loops.
    """

    RISK_TIER_CHOICES = [
        ("High Intent",      "High Intent"),
        ("Medium Intent",    "Medium Intent"),
        ("Low Intent",       "Low Intent"),
        ("At Risk of Churn", "At Risk of Churn"),
    ]

    # Request metadata
    request_id          = models.CharField(max_length=64, unique=True, db_index=True)
    customer_id         = models.CharField(max_length=20, blank=True, null=True, db_index=True)
    created_at          = models.DateTimeField(auto_now_add=True, db_index=True)

    # Input snapshot (key signals only)
    session_duration    = models.FloatField(null=True)
    cart_adds           = models.IntegerField(null=True)
    pages_viewed        = models.IntegerField(null=True)
    prev_purchases      = models.IntegerField(null=True)
    avg_order_value     = models.FloatField(null=True)
    device_type         = models.CharField(max_length=20, blank=True)
    traffic_source      = models.CharField(max_length=30, blank=True)
    product_category    = models.CharField(max_length=30, blank=True)
    membership_tier     = models.CharField(max_length=20, blank=True)

    # Prediction output
    purchase_probability = models.FloatField()
    purchase_prediction  = models.IntegerField()          # 0 or 1
    predicted_revenue    = models.FloatField(default=0.0)
    risk_tier            = models.CharField(max_length=20, choices=RISK_TIER_CHOICES)
    recommendation       = models.TextField(blank=True)
    threshold_used       = models.FloatField(default=0.5)

    # Feedback (optional — set later for retraining)
    actual_purchased     = models.IntegerField(null=True, blank=True)
    actual_revenue       = models.FloatField(null=True, blank=True)
    feedback_received    = models.BooleanField(default=False)

    class Meta:
        ordering        = ["-created_at"]
        verbose_name    = "Prediction Log"
        verbose_name_plural = "Prediction Logs"

    def __str__(self):
        return (
            f"[{self.request_id}] customer={self.customer_id} "
            f"pred={self.purchase_prediction} prob={self.purchase_probability:.2f}"
        )


class BatchJob(models.Model):
    """Tracks batch prediction jobs."""

    STATUS_CHOICES = [
        ("pending",    "Pending"),
        ("processing", "Processing"),
        ("completed",  "Completed"),
        ("failed",     "Failed"),
    ]

    job_id         = models.CharField(max_length=64, unique=True, db_index=True)
    created_at     = models.DateTimeField(auto_now_add=True)
    completed_at   = models.DateTimeField(null=True, blank=True)
    status         = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    total_records  = models.IntegerField(default=0)
    buyers_count   = models.IntegerField(default=0)
    total_revenue  = models.FloatField(default=0.0)
    error_message  = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"BatchJob [{self.job_id}] status={self.status} records={self.total_records}"
