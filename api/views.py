"""
django_app/api/views.py
All API views for the E-COM Purchase Prediction service.

Endpoints:
  POST /api/v1/predict/         — single prediction
  POST /api/v1/predict/batch/   — batch predictions (up to 1000)
  POST /api/v1/feedback/        — record actual purchase outcome
  GET  /api/v1/health/          — service health check
  GET  /api/v1/model/info/      — model metadata and top features
  GET  /api/v1/logs/            — recent prediction logs
  GET  /api/v1/stats/           — aggregated statistics

No inheritance chains beyond APIView — each view is kept simple and flat.
"""

import uuid
import json
import traceback
import os
from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from .serializers import (
    PredictionInputSerializer,
    BatchPredictionInputSerializer,
    FeedbackSerializer,
    PredictionLogSerializer,
    BatchJobSerializer,
)
from .models import PredictionLog, BatchJob

import sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from ml.model.predict import predict_single, predict_batch
from ml.utils.logger import get_logger

log = get_logger(__name__)

ARTIFACTS_DIR = os.path.join(ROOT, "artifacts")


# ── 1. Single Prediction ───────────────────────────────────────────────────────

class PredictView(APIView):
    """
    POST /api/v1/predict/
    Predict whether one customer will purchase and estimate their revenue.
    """

    def post(self, request):
        # Validate the input
        serializer = PredictionInputSerializer(data=request.data)
        if not serializer.is_valid():
            log.warning("Invalid input: " + str(serializer.errors))
            return Response(
                {"error": "Invalid input", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )\

        data = serializer.validated_data
        threshold = data.pop("threshold", 0.5)
        request_id = str(uuid.uuid4())

        try:
            # Make the prediction
            result = predict_single(data, threshold=threshold)

            # Save to database (if this fails, we still return the prediction)
            try:
                PredictionLog.objects.create(
                    request_id=request_id,
                    customer_id=data.get("customer_id", "ANON"),
                    session_duration=data.get("session_duration_mins"),
                    cart_adds=data.get("cart_adds"),
                    pages_viewed=data.get("pages_viewed"),
                    prev_purchases=data.get("prev_purchases"),
                    avg_order_value=data.get("avg_order_value"),
                    device_type=data.get("device_type", ""),
                    traffic_source=data.get("traffic_source", ""),
                    product_category=data.get("product_category", ""),
                    membership_tier=data.get("membership_tier", ""),
                    purchase_probability=result["purchased_probability"],
                    purchase_prediction=result["purchased_prediction"],
                    predicted_revenue=result["predicted_revenue"],
                    risk_tier=result["risk_tier"],
                    recommendation=result["recommendation"],
                    threshold_used=threshold,
                )
            except Exception as db_error:
                log.warning("DB log failed (non-critical): " + str(db_error))

            response_data = {"request_id": request_id, "customer_id": data.get("customer_id")}
            response_data.update(result)
            return Response(response_data, status=status.HTTP_200_OK)

        except Exception as e:
            log.error("Prediction error: " + str(e) + "\n" + traceback.format_exc())
            return Response(
                {"error": "Prediction failed", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ── 2. Batch Prediction ────────────────────────────────────────────────────────

class BatchPredictView(APIView):
    """
    POST /api/v1/predict/batch/
    Score up to 1000 customers in a single request.

    Request body:
    {
        "threshold": 0.5,
        "records": [ {...}, {...} ]
    }
    """

    def post(self, request):
        serializer = BatchPredictionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid input", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        records = serializer.validated_data["records"]
        threshold = serializer.validated_data.get("threshold", 0.5)
        job_id = str(uuid.uuid4())

        # Create a job record in the database
        job = None
        try:
            job = BatchJob.objects.create(
                job_id=job_id,
                status="processing",
                total_records=len(records),
            )
        except Exception:
            pass  # If DB fails, continue without tracking

        try:
            predictions = predict_batch(records, threshold=threshold)

            # Calculate summary stats
            buyers_count = sum(1 for p in predictions if p["purchased_prediction"] == 1)
            total_revenue = sum(p["predicted_revenue"] for p in predictions)
            purchase_rate = round(buyers_count / max(len(predictions), 1), 4)

            # Update job status
            if job:
                job.status = "completed"
                job.buyers_count = buyers_count
                job.total_revenue = total_revenue
                job.completed_at = timezone.now()
                job.save()

            log.info(
                "Batch [" + job_id + "]: " + str(len(records)) + " records | " +
                str(buyers_count) + " buyers (" + str(round(purchase_rate * 100, 1)) + "%)"
            )

            return Response(
                {
                    "job_id": job_id,
                    "total_records": len(predictions),
                    "buyers_count": buyers_count,
                    "total_revenue": round(total_revenue, 2),
                    "purchase_rate": purchase_rate,
                    "predictions": predictions,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            if job:
                job.status = "failed"
                job.error_message = str(e)
                job.save()
            log.error("Batch prediction error [" + job_id + "]: " + str(e))
            return Response(
                {"error": "Batch prediction failed", "detail": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ── 3. Feedback ────────────────────────────────────────────────────────────────

class FeedbackView(APIView):
    """
    POST /api/v1/feedback/
    Record what actually happened (did the customer buy?) for a past prediction.
    Useful for monitoring model accuracy over time.

    Request body:
    {
        "request_id":       "uuid-of-original-request",
        "actual_purchased": 1,
        "actual_revenue":   2100.00
    }
    """

    def post(self, request):
        serializer = FeedbackSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid input", "details": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = serializer.validated_data

        try:
            log_entry = PredictionLog.objects.get(request_id=data["request_id"])
            log_entry.actual_purchased = data["actual_purchased"]
            log_entry.actual_revenue = data.get("actual_revenue", 0.0)
            log_entry.feedback_received = True
            log_entry.save()

            was_correct = int(log_entry.purchase_prediction == data["actual_purchased"])

            log.info(
                "Feedback received for [" + data["request_id"] + "] — " +
                "predicted=" + str(log_entry.purchase_prediction) +
                " actual=" + str(data["actual_purchased"]) +
                " correct=" + str(bool(was_correct))
            )

            return Response(
                {
                    "status": "Feedback recorded",
                    "request_id": data["request_id"],
                    "correct": bool(was_correct),
                    "predicted": log_entry.purchase_prediction,
                    "actual": data["actual_purchased"],
                },
                status=status.HTTP_200_OK,
            )

        except PredictionLog.DoesNotExist:
            return Response(
                {"error": "request_id '" + data["request_id"] + "' not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        except Exception as e:
            log.error("Feedback error: " + str(e))
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ── 4. Health Check ────────────────────────────────────────────────────────────

class HealthView(APIView):
    """GET /api/v1/health/ — checks if all model files are present."""

    def get(self, request):
        clf_exists = os.path.exists(os.path.join(ARTIFACTS_DIR, "model_clf.pkl"))
        reg_exists = os.path.exists(os.path.join(ARTIFACTS_DIR, "model_reg.pkl"))
        prep_exists = os.path.exists(os.path.join(ARTIFACTS_DIR, "preprocessor.pkl"))

        all_ready = clf_exists and reg_exists and prep_exists

        return Response(
            {
                "status": "healthy" if all_ready else "degraded",
                "models_loaded": all_ready,
                "artifacts": {
                    "classifier": clf_exists,
                    "regressor": reg_exists,
                    "preprocessor": prep_exists,
                },
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
            status=status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


# ── 5. Model Info ──────────────────────────────────────────────────────────────

class ModelInfoView(APIView):
    """GET /api/v1/model/info/ — returns model metadata and top features."""

    def get(self, request):
        try:
            info = {
                "classification_model": "RandomForestClassifier",
                "regression_model": "RandomForestRegressor",
                "artifacts_dir": ARTIFACTS_DIR,
                "models_loaded": os.path.exists(os.path.join(ARTIFACTS_DIR, "model_clf.pkl")),
                "feature_count": 29,
                "target_classification": "purchased (0 or 1)",
                "target_regression": "revenue (rupees, buyers only)",
            }

            # Attach top feature importances if the file exists
            fi_path = os.path.join(ARTIFACTS_DIR, "feature_importance_clf.csv")
            if os.path.exists(fi_path):
                import pandas as pd
                fi_df = pd.read_csv(fi_path).head(10)
                info["top_features_classification"] = fi_df.to_dict(orient="records")

            # Attach latest training metrics if available
            metrics_path = os.path.join(ARTIFACTS_DIR, "metrics.json")
            if os.path.exists(metrics_path):
                with open(metrics_path) as f:
                    info["latest_metrics"] = json.load(f)

            return Response(info, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ── 6. Prediction Logs ─────────────────────────────────────────────────────────

class PredictionLogsView(APIView):
    """
    GET /api/v1/logs/
    Returns recent prediction logs.
    Optional query params: customer_id, risk_tier, purchased, limit
    """

    def get(self, request):
        try:
            queryset = PredictionLog.objects.all()

            # Apply optional filters
            customer_id = request.query_params.get("customer_id")
            risk_tier = request.query_params.get("risk_tier")
            purchased = request.query_params.get("purchased")
            limit = min(int(request.query_params.get("limit", 50)), 500)

            if customer_id:
                queryset = queryset.filter(customer_id=customer_id)
            if risk_tier:
                queryset = queryset.filter(risk_tier=risk_tier)
            if purchased is not None:
                queryset = queryset.filter(purchase_prediction=int(purchased))

            queryset = queryset[:limit]
            serializer = PredictionLogSerializer(queryset, many=True)

            return Response(
                {"count": len(serializer.data), "results": serializer.data},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ── 7. Statistics Dashboard ────────────────────────────────────────────────────

class StatsView(APIView):
    """
    GET /api/v1/stats/
    Returns aggregated prediction statistics for different time windows.
    """

    def get(self, request):
        try:
            from django.db.models import Count, Avg, Sum

            now = timezone.now()
            stats = {}

            time_windows = [
                ("last_24h", timedelta(hours=24)),
                ("last_7d", timedelta(days=7)),
                ("last_30d", timedelta(days=30)),
                ("all_time", None),
            ]

            for label, delta in time_windows:
                queryset = PredictionLog.objects.all()

                # Filter by time window if applicable
                if delta is not None:
                    queryset = queryset.filter(created_at__gte=now - delta)

                total = queryset.count()
                buyers = queryset.filter(purchase_prediction=1).count()
                total_revenue = queryset.aggregate(s=Sum("predicted_revenue"))["s"] or 0.0
                avg_prob = queryset.aggregate(a=Avg("purchase_probability"))["a"] or 0.0

                # Feedback accuracy (only for rows that have received feedback)
                feedback_qs = queryset.filter(feedback_received=True)
                feedback_total = feedback_qs.count()
                correct_count = sum(
                    1 for row in feedback_qs.values("purchase_prediction", "actual_purchased")
                    if row["purchase_prediction"] == row["actual_purchased"]
                )

                stats[label] = {
                    "total_predictions": total,
                    "buyers_predicted": buyers,
                    "purchase_rate_pct": round(buyers / max(total, 1) * 100, 2),
                    "total_rev_predicted": round(total_revenue, 2),
                    "avg_purchase_prob": round(avg_prob, 4),
                    "feedback_accuracy": round(correct_count / max(feedback_total, 1) * 100, 2),
                    "feedback_count": feedback_total,
                }

            # Risk tier breakdown (all time)
            tier_breakdown = {}
            for item in PredictionLog.objects.values("risk_tier").annotate(n=Count("id")):
                tier_breakdown[item["risk_tier"]] = item["n"]

            return Response(
                {"stats": stats, "risk_tier_breakdown": tier_breakdown},
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            log.error("Stats error: " + str(e))
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
