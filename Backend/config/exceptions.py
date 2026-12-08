from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status


def patilone_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return Response(
            {"error": str(exc) or "Internal server error"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    data = response.data
    if isinstance(data, dict):
        if "detail" in data and "error" not in data:
            detail = data["detail"]
            new_data = {"error": str(detail)}
            if hasattr(detail, "code"):
                new_data["code"] = str(detail.code)
            response.data = new_data
    elif isinstance(data, list) and data:
        response.data = {"error": str(data[0])}

    return response
