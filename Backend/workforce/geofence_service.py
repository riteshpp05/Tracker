import math
from workforce.models import OfficeGeofence


def calculate_distance_meters(lat1, lon1, lat2, lon2):
    if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
        return float("inf")
    r = 6371e3
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    dphi = math.radians(float(lat2) - float(lat1))
    dlam = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * (math.sin(dlam / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(r * c)


def evaluate_location(latitude, longitude):
    geofences = list(OfficeGeofence.objects.filter(is_active=True).order_by("id"))
    if not geofences:
        return {"isCompliant": True, "nearestGeofence": None, "distanceMeters": 0, "workMode": "OFFICE"}

    nearest = None
    min_dist = float("inf")
    for geo in geofences:
        dist = calculate_distance_meters(latitude, longitude, geo.latitude, geo.longitude)
        if dist < min_dist:
            min_dist = dist
            nearest = geo

    is_compliant = bool(nearest and min_dist <= nearest.radius_meters)
    return {
        "isCompliant": is_compliant,
        "nearestGeofence": nearest,
        "distanceMeters": min_dist,
        "workMode": "OFFICE" if is_compliant else "REMOTE",
    }
