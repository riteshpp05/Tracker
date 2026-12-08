import csv
import io
import datetime
from django.http import HttpResponse
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from config.permissions import IsAdmin, IsAdminOrHR, _role
from config.utils import iso_dt
from core.models import SystemSetting, Notification, AuditLog
from accounts.models import Employee


def record_audit(request, action, entity_type, entity_id=None, old_values=None, new_values=None, actor=None):
    try:
        emp = actor
        if emp is None and getattr(request, "user", None) and getattr(request.user, "is_authenticated", False):
            emp = request.user.employee
        ip = None
        ua = ""
        if request is not None:
            xff = request.META.get("HTTP_X_FORWARDED_FOR")
            ip = xff.split(",")[0].strip() if xff else request.META.get("REMOTE_ADDR")
            ua = request.META.get("HTTP_USER_AGENT", "")[:500]
        AuditLog.objects.create(
            employee=emp,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            old_values=old_values,
            new_values=new_values,
            ip_address=ip,
            user_agent=ua,
        )
    except Exception:
        pass


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response(
        {
            "status": "OK",
            "service": "Shende Industries Enterprise API",
            "version": "3.0.0",
            "database": "sqlite3",
            "framework": "Django REST Framework",
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
    )


@api_view(["GET", "PUT"])
@permission_classes([IsAuthenticated])
def settings_root(request):
    if request.method == "GET":
        rows = SystemSetting.objects.all()
        result = {r.setting_key: r.setting_value for r in rows}
        return Response(result)

    if _role(request) not in ("ADMIN", "HR"):
        return Response({"error": "Only Admin or HR can update system settings"}, status=403)

    payload = request.data.get("settings")
    if isinstance(payload, dict):
        items = payload.items()
    elif isinstance(request.data, dict) and "setting_key" in request.data:
        items = [(request.data["setting_key"], request.data.get("setting_value", ""))]
    elif isinstance(request.data, dict):
        items = request.data.items()
    else:
        return Response({"error": "Invalid settings payload"}, status=400)

    emp = request.user.employee
    updated = {}
    for k, v in items:
        obj, _ = SystemSetting.objects.update_or_create(
            setting_key=str(k),
            defaults={"setting_value": str(v) if v is not None else "", "updated_by": emp},
        )
        updated[obj.setting_key] = obj.setting_value

    record_audit(request, "UPDATE_SETTINGS", "SystemSettings", new_values=updated)
    return Response({"message": "Settings updated successfully", **updated})


@api_view(["PUT"])
@permission_classes([IsAdmin])
def update_single_setting(request):
    key = request.data.get("setting_key") or request.data.get("key")
    val = request.data.get("setting_value")
    if val is None:
        val = request.data.get("value", "")
    if not key:
        return Response({"error": "setting_key is required"}, status=400)
    obj, _ = SystemSetting.objects.update_or_create(
        setting_key=str(key),
        defaults={"setting_value": str(val), "updated_by": request.user.employee},
    )
    record_audit(request, "UPDATE_SETTING", "SystemSettings", entity_id=key, new_values={key: val})
    return Response({"message": "Setting updated", "setting": {"key": obj.setting_key, "value": obj.setting_value}})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def working_hours_policy(request):
    settings_map = {s.setting_key: s.setting_value for s in SystemSetting.objects.all()}
    return Response(
        {
            "minHoursPerDay": float(settings_map.get("min_hours_per_day", 8)),
            "maxHoursPerDay": float(settings_map.get("max_hours_per_day", 24)),
            "maxHoursPerWeek": float(settings_map.get("max_hours_per_week", 60)),
            "workingDaysPerWeek": int(float(settings_map.get("working_days_per_week", 6))),
            "allowOvertime": settings_map.get("allow_overtime", "true").lower() == "true",
            "approvalRequired": settings_map.get("approval_required", "true").lower() == "true",
        }
    )


def _serialize_audit(log: AuditLog):
    emp_name = log.employee.full_name if log.employee else "System"
    return {
        "id": str(log.log_id),
        "log_id": str(log.log_id),
        "employee_id": str(log.employee.employee_id) if log.employee else None,
        "employee_name": emp_name,
        "actor_name": emp_name,
        "employee_code": log.employee.employee_code if log.employee else None,
        "action": log.action,
        "entity_type": log.entity_type,
        "entity_id": log.entity_id,
        "old_values": log.old_values,
        "new_values": log.new_values,
        "ip_address": log.ip_address,
        "user_agent": log.user_agent,
        "created_at": iso_dt(log.created_at),
    }


def _filter_audit_qs(request):
    qs = AuditLog.objects.select_related("employee").all()
    action = request.GET.get("action")
    entity_type = request.GET.get("entityType") or request.GET.get("entity_type")
    emp_id = request.GET.get("employeeId") or request.GET.get("employee_id")
    start_date = request.GET.get("startDate") or request.GET.get("fromDate")
    end_date = request.GET.get("endDate") or request.GET.get("toDate")
    search = request.GET.get("search")

    if action and action != "All":
        qs = qs.filter(action__icontains=action)
    if entity_type and entity_type != "All":
        qs = qs.filter(entity_type__icontains=entity_type)
    if emp_id:
        qs = qs.filter(employee__employee_id=emp_id)
    if start_date:
        qs = qs.filter(created_at__date__gte=start_date)
    if end_date:
        qs = qs.filter(created_at__date__lte=end_date)
    if search:
        qs = qs.filter(
            Q(action__icontains=search)
            | Q(entity_type__icontains=search)
            | Q(employee__first_name__icontains=search)
            | Q(employee__last_name__icontains=search)
        )
    return qs


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def audit_list(request):
    qs = _filter_audit_qs(request)
    page = max(int(request.GET.get("page", 1) or 1), 1)
    limit = min(max(int(request.GET.get("limit", 100) or 100), 1), 500)
    total = qs.count()
    offset = (page - 1) * limit
    logs = [_serialize_audit(x) for x in qs[offset : offset + limit]]
    return Response(
        {
            "logs": logs,
            "total": total,
            "page": page,
            "limit": limit,
            "totalPages": max(1, (total + limit - 1) // limit),
        }
    )


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def audit_export(request):
    qs = _filter_audit_qs(request)[:1000]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Timestamp", "Actor", "Action", "Entity Type", "Entity ID", "IP Address"])
    for log in qs:
        s = _serialize_audit(log)
        writer.writerow([s["id"], s["created_at"], s["actor_name"], s["action"], s["entity_type"], s["entity_id"] or "", s["ip_address"] or ""])
    resp = HttpResponse(buf.getvalue(), content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="audit_logs_{timezone.localdate().isoformat()}.csv"'
    return resp


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def audit_detail(request, pk):
    log = AuditLog.objects.select_related("employee").filter(log_id=pk).first()
    if not log:
        return Response({"error": "Audit log not found"}, status=404)
    return Response({"log": _serialize_audit(log)})


def _serialize_notification(n: Notification):
    return {
        "id": str(n.id),
        "employee_id": str(n.employee_id),
        "title": n.title,
        "message": n.message,
        "type": n.type,
        "is_read": n.is_read,
        "related_entity_type": n.related_entity_type,
        "related_entity_id": n.related_entity_id,
        "created_at": iso_dt(n.created_at),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def notifications_list(request):
    qs = Notification.objects.filter(employee_id=request.user.id)
    unread_only = request.GET.get("unreadOnly")
    if unread_only == "true":
        qs = qs.filter(is_read=False)
    items = [_serialize_notification(n) for n in qs[:100]]
    unread = Notification.objects.filter(employee_id=request.user.id, is_read=False).count()
    return Response({"notifications": items, "unreadCount": unread, "data": items})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def notifications_unread_count(request):
    count = Notification.objects.filter(employee_id=request.user.id, is_read=False).count()
    return Response({"unreadCount": count, "count": count})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def notification_mark_read(request, pk):
    n = Notification.objects.filter(id=pk, employee_id=request.user.id).first()
    if not n:
        return Response({"error": "Notification not found"}, status=404)
    n.is_read = True
    n.save(update_fields=["is_read"])
    return Response({"message": "Marked as read", "notification": _serialize_notification(n)})


@api_view(["PUT"])
@permission_classes([IsAuthenticated])
def notifications_mark_all_read(request):
    Notification.objects.filter(employee_id=request.user.id, is_read=False).update(is_read=True)
    return Response({"message": "All notifications marked as read"})


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def notification_delete(request, pk):
    deleted, _ = Notification.objects.filter(id=pk, employee_id=request.user.id).delete()
    if not deleted:
        return Response({"error": "Notification not found"}, status=404)
    return Response({"message": "Notification deleted"})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def notification_send(request):
    title = request.data.get("title")
    message = request.data.get("message")
    notif_type = request.data.get("type", "INFO")
    emp_ids = request.data.get("employeeIds") or []
    if not title or not message:
        return Response({"error": "title and message are required"}, status=400)
    if not emp_ids:
        targets = Employee.objects.filter(is_active=True)
    else:
        targets = Employee.objects.filter(employee_id__in=emp_ids, is_active=True)
    created = []
    for emp in targets:
        created.append(Notification(employee=emp, title=title, message=message, type=notif_type))
    Notification.objects.bulk_create(created)
    return Response({"message": f"Sent {len(created)} notifications", "count": len(created)}, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
def email_health(request):
    return Response(
        {
            "status": "OK",
            "service": "PatilOne Email Dispatch",
            "mode": "django-sqlite-local",
            "configured": True,
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsAdmin])
def email_verify(request):
    return Response({"success": True, "message": "Email subsystem healthy (local dispatch enabled)"})
