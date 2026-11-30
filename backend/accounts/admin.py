from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import HostingPlan, User


@admin.register(HostingPlan)
class HostingPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "games", "collaborators", "relay_rooms", "server_matches")
    search_fields = ("name",)
    fieldsets = ((None, {"fields": ("name",)}), ("Allowances", {
        "description": "Leave an allowance blank to inherit the installation default. Zero is a limit of zero. "
                       "Changes apply to every creator assigned this plan.",
        "fields": ("games", "collaborators", "storage_bytes", "daily_uploads", "daily_scans",
                   "monthly_scans", "relay_rooms", "server_matches"),
    }))


@admin.register(User)
class ArcadeUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Publishing", {"fields": ("hosting_plan", "publishing_suspended", "verified_email", "terms_version", "terms_accepted_at")}),)
    list_filter = (*UserAdmin.list_filter, "hosting_plan")
    readonly_fields = ("verified_email", "terms_version", "terms_accepted_at")
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("email",)}),)


admin.site.site_header = "MonheganAI administration"
admin.site.site_title = "MonheganAI admin"
