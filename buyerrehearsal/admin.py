from django.contrib import admin, messages

from .models import Audit, Coach, Exercise, Meeting, Practice, Profile, Slot, Transcript


@admin.register(Coach)
class CoachAdmin(admin.ModelAdmin):
    list_display = ("name", "languages", "approved")
    list_filter = ("approved",)
    actions = ("approve",)

    @admin.action(description="Approve selected coach profiles")
    def approve(self, request, queryset):
        count = queryset.update(approved=True)
        for coach in queryset:
            Audit.objects.create(actor=request.user, action="coach.approved", target=f"coach:{coach.pk}")
        self.message_user(request, f"{count} coach profile(s) approved.", messages.SUCCESS)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "display_name", "language", "practice_language", "guest", "email_verified")
    list_filter = ("language", "practice_language", "guest", "email_verified")
    search_fields = ("user__username", "user__email", "display_name", "email_normalized")


@admin.register(Practice)
class PracticeAdmin(admin.ModelAdmin):
    list_display = ("user", "mode_key", "language", "created", "transcript_saved")
    list_filter = ("mode_key", "language", "transcript_saved")


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ("id", "student", "slot", "state", "outcome")
    list_filter = ("state", "outcome")


@admin.register(Audit)
class AuditAdmin(admin.ModelAdmin):
    list_display = ("created", "actor", "action", "target")
    list_filter = ("action",)
    readonly_fields = ("actor", "action", "target", "meta", "created")


admin.site.register(Slot)
admin.site.register(Transcript)
admin.site.register(Exercise)