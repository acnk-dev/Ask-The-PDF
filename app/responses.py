from typing import Any

from fastapi.responses import JSONResponse


def api_response(code: int, message: str, data: Any = None) -> JSONResponse:
    content = {
        "status": "success" if code < 400 else "error",
        "code": code,
        "message": message,
        "data": data,
    }
    return JSONResponse(
        status_code=code,
        content={key: value for key, value in content.items() if value is not None},
    )