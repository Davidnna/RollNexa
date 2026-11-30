from django.http import JsonResponse
from django.shortcuts import redirect


class ForcePasswordChangeMiddleware:
    """Require newly provisioned accounts to change their initial password."""

    allowed_url_names = {
        "password_change",
        "logout",
        "api_csrf",
        "api_session",
        "api_logout",
        "api_password_change",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = getattr(request, "resolver_match", None)
        if request.session.get("rollnexa_new_user_credentials") and (
            not match or match.url_name != "user_created"
        ):
            request.session.pop("rollnexa_new_user_credentials", None)

        frontend_paths = {
            "/",
            "/about/",
            "/features/",
            "/how-it-works/",
            "/contact/",
            "/privacy/",
            "/terms/",
            "/login/",
        }
        if request.path == "/app" or request.path.startswith("/app/") or request.path in frontend_paths:
            return None

        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return None

        profile = getattr(user, "profile", None)
        if not profile or not profile.must_change_password:
            return None

        if match and match.url_name in self.allowed_url_names:
            return None

        if request.path.startswith("/api/"):
            response = JsonResponse(
                {"detail": "Change your initial password before using this part of RollNexa."},
                status=403,
            )
            response["Cache-Control"] = "no-store, private"
            return response

        return redirect("password_change")
