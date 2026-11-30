from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class ArcadeUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Publishing", {"fields": ("publishing_suspended", "verified_email", "terms_version", "terms_accepted_at")}),)
    readonly_fields = ("verified_email", "terms_version", "terms_accepted_at")
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("email",)}),)


admin.site.site_header = "MonheganAI administration"
admin.site.site_title = "MonheganAI admin"
