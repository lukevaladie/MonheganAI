from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from accounts.models import HostingLimits
from workspace import service
from .models import Membership, Project, Role


class MembersFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        remaining = [form.cleaned_data for form in self.forms
                     if hasattr(form, "cleaned_data") and not form.cleaned_data.get("DELETE")]
        if not any(row.get("role") == Role.OWNER for row in remaining):
            raise ValidationError("Keep at least one owner on this game.")
        if self.instance.pk:
            project = Project.objects.select_for_update(no_key=True).get(pk=self.instance.pk)
            existing = project.memberships.exclude(user_id=project.created_by_id).exclude(role=Role.PLAYER).count()
            editing = sum(1 for row in remaining if row.get("user") and row["user"].pk != project.created_by_id
                          and row.get("role") and row["role"] != Role.PLAYER)
            reservations = project.invites.filter(used_at__isnull=True).exclude(role=Role.PLAYER).count()
            if editing > existing and editing + reservations > HostingLimits.for_creator(project.created_by).collaborators:
                raise ValidationError("This game has no collaborator places available. Withdraw an unused editing invite or remove a collaborator.")


class MemberInline(admin.TabularInline):
    model = Membership
    formset = MembersFormSet
    autocomplete_fields = ("user",)
    extra = 0
    fields = ("user", "role", "can_accept_proposals")


class ProjectForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        try:
            from serving.policy import service_origins
            data["service_origins"] = service_origins(data.get("service_origins") or [])
            service.check_privacy(data.get("private", False))
            service.arcade_details(self.instance, cover_path=data.get("cover_path"))
        except (ValueError, service.WorkspaceError) as exc:
            raise ValidationError(str(exc)) from None
        if data.get("listed") and (data.get("private") or not self.instance.published_sha):
            self.add_error("listed", "Only a published public game can be listed.")
        return data


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    form = ProjectForm
    list_display = ("name", "slug", "created_by", "listed", "private", "published_at")
    search_fields = ("name", "slug", "created_by__username")
    list_filter = ("listed", "private", "player_mode")
    readonly_fields = ("slug", "created_by", "created_at", "published_sha", "published_at", "fork_credit")
    inlines = (MemberInline,)
    actions = ("unpublish", "suspend")

    @admin.action(description="Suspend all play links and new room admissions")
    def suspend(self, request, queryset):
        queryset.update(suspended=True, listed=False)

    def has_add_permission(self, request):
        return False  # The maker creates the workspace and its first owner together.

    @admin.action(description="Unpublish selected games", permissions=["change"])
    def unpublish(self, request, queryset):
        count = queryset.update(published_sha="", published_at=None, listed=False)
        self.message_user(request, f"Unpublished {count} game(s).")

    def delete_model(self, request, obj):
        service.remove_project_files_and_data(obj)

    def delete_queryset(self, request, queryset):
        for game in queryset:
            self.delete_model(request, game)
