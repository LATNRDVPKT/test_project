"""
django_app/api/serializers.py
DRF serializers — input validation + response shaping for all API endpoints.
"""

from rest_framework import serializers
from .models import PredictionLog, BatchJob


# ── Input serializers ─────────────────────────────────────────────────────────
class PredictionInputSerializer(serializers.Serializer):
    """Validates a single customer session payload."""

    # Identifiers
    customer_id         = serializers.CharField(max_length=20,  required=False, default="ANON")

    # Demographics
    customer_age        = serializers.IntegerField(min_value=18, max_value=100, default=30)
    gender              = serializers.ChoiceField(
        choices=["Male", "Female", "Other"], required=False, default="Other"
    )
    region              = serializers.ChoiceField(
        choices=["North", "South", "East", "West", "Central"],
        required=False, default="North"
    )

    # Account
    account_age_days    = serializers.IntegerField(min_value=0,  max_value=5000, default=180)
    membership_tier     = serializers.ChoiceField(
        choices=["Bronze", "Silver", "Gold", "Platinum"], default="Bronze"
    )
    prev_purchases      = serializers.IntegerField(min_value=0,  max_value=500,  default=0)
    avg_order_value     = serializers.FloatField(min_value=0,    max_value=100000, default=500.0)
    days_since_last_purchase = serializers.IntegerField(
        min_value=0, max_value=999, default=999
    )

    # Session behaviour
    session_duration_mins    = serializers.FloatField(min_value=0, max_value=300,  default=5.0)
    pages_viewed             = serializers.IntegerField(min_value=0, max_value=200, default=3)
    products_viewed          = serializers.IntegerField(min_value=0, max_value=100, default=2)
    time_on_product_page_mins= serializers.FloatField(min_value=0, max_value=60,   default=1.0)
    search_queries           = serializers.IntegerField(min_value=0, max_value=50,  default=1)
    cart_adds                = serializers.IntegerField(min_value=0, max_value=50,  default=0)
    cart_removes             = serializers.IntegerField(min_value=0, max_value=50,  default=0)
    wishlist_adds            = serializers.IntegerField(min_value=0, max_value=30,  default=0)
    reviews_read             = serializers.IntegerField(min_value=0, max_value=50,  default=0)
    discount_used_pct        = serializers.FloatField(min_value=0.0, max_value=1.0, default=0.0)

    # Traffic & device
    device_type         = serializers.ChoiceField(
        choices=["Mobile", "Desktop", "Tablet"], default="Mobile"
    )
    traffic_source      = serializers.ChoiceField(
        choices=["Organic", "Paid_Ad", "Email", "Social", "Direct", "Referral"],
        default="Organic"
    )
    product_category    = serializers.ChoiceField(
        choices=["Electronics", "Fashion", "Home_Kitchen", "Beauty", "Sports",
                 "Books", "Toys", "Grocery", "Automotive", "Jewellery"],
        default="Electronics"
    )
    customer_segment    = serializers.ChoiceField(
        choices=["New", "Returning", "Loyal", "At_Risk", "Lapsed"],
        default="New"
    )

    # Optional threshold override
    threshold           = serializers.FloatField(
        min_value=0.01, max_value=0.99, required=False, default=0.5
    )

    def validate(self, data):
        if data.get("cart_removes", 0) > data.get("cart_adds", 0):
            raise serializers.ValidationError(
                "cart_removes cannot exceed cart_adds."
            )
        return data


class BatchPredictionInputSerializer(serializers.Serializer):
    """Wraps a list of prediction inputs for batch endpoint."""
    records   = PredictionInputSerializer(many=True)
    threshold = serializers.FloatField(
        min_value=0.01, max_value=0.99, required=False, default=0.5
    )

    def validate_records(self, value):
        if len(value) == 0:
            raise serializers.ValidationError("records list cannot be empty.")
        if len(value) > 1000:
            raise serializers.ValidationError("Maximum 1000 records per batch request.")
        return value


class FeedbackSerializer(serializers.Serializer):
    """Submits actual purchase outcome for a previous prediction."""
    request_id       = serializers.CharField(max_length=64)
    actual_purchased = serializers.IntegerField(min_value=0, max_value=1)
    actual_revenue   = serializers.FloatField(min_value=0, required=False, default=0.0)


# ── Response serializers ──────────────────────────────────────────────────────
class PredictionOutputSerializer(serializers.Serializer):
    customer_id              = serializers.CharField()
    purchased_probability    = serializers.FloatField()
    purchased_prediction     = serializers.IntegerField()
    predicted_revenue        = serializers.FloatField()
    risk_tier                = serializers.CharField()
    recommendation           = serializers.CharField()
    threshold_used           = serializers.FloatField()
    request_id               = serializers.CharField()


class BatchPredictionOutputSerializer(serializers.Serializer):
    job_id          = serializers.CharField()
    total_records   = serializers.IntegerField()
    buyers_count    = serializers.IntegerField()
    total_revenue   = serializers.FloatField()
    purchase_rate   = serializers.FloatField()
    predictions     = serializers.ListField(child=serializers.DictField())


class ModelInfoSerializer(serializers.Serializer):
    classification_model = serializers.CharField()
    regression_model     = serializers.CharField()
    feature_count        = serializers.IntegerField()
    artifacts_dir        = serializers.CharField()
    models_loaded        = serializers.BooleanField()


# ── Model serializers ─────────────────────────────────────────────────────────
class PredictionLogSerializer(serializers.ModelSerializer):
    class Meta:
        model  = PredictionLog
        fields = "__all__"


class BatchJobSerializer(serializers.ModelSerializer):
    class Meta:
        model  = BatchJob
        fields = "__all__"
