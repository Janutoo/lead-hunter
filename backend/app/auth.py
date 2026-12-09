"""Request guard. Lead Hunter is a local, single-user tool with no login.

State-changing calls must carry a custom header that only our own frontend sends. A browser cannot
set it cross-site without a CORS preflight (which we never allow), so other websites cannot make
your browser start jobs or edit leads on http://localhost.
"""

from fastapi import HTTPException, Request, status

APP_HEADER = "x-requested-with"
APP_HEADER_VALUE = "leadhunter"


def require_app_header(request: Request) -> None:
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and request.headers.get(APP_HEADER) != APP_HEADER_VALUE
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Brak nagłówka żądania aplikacji")
