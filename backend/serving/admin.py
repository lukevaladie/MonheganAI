from django.contrib import admin

from .models import BuildReview, PlayerNote
from .moderation import disable_review


@admin.register(BuildReview)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("project", "revision", "status", "disabled", "checked_at")
    list_filter = ("status", "disabled")
    search_fields = ("project__slug", "revision", "detail")
    readonly_fields = tuple(field.name for field in BuildReview._meta.fields)
    actions = ("disable", "approve_origins")

    @admin.action(description="Approve the displayed external origins for these revisions", permissions=["change"])
    def approve_origins(self, request, queryset):
        queryset.filter(disabled=False).exclude(origin_purpose="").update(origins_approved=True)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Disable selected revisions and restore a previous approved release", permissions=["change"])
    def disable(self, request, queryset):
        for review in queryset:
            disable_review(review)
        self.message_user(request, "Selected revisions disabled.")


@admin.register(PlayerNote)
class SafetyReportAdmin(admin.ModelAdmin):
    list_display = ("project", "revision", "created_at")
    search_fields = ("project__slug", "revision")
    readonly_fields = tuple(field.name for field in PlayerNote._meta.fields)
    def get_queryset(self, request):
        return super().get_queryset(request).filter(kind="report")
    def has_add_permission(self, request):
        return False
